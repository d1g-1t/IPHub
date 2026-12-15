import hashlib
import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select

from ip_hub.application import docket, watch
from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.domain import enforcement as rules
from ip_hub.domain.enums import (
    AlertStatus,
    CaseStage,
    DeadlineKind,
    Forum,
    PartyKind,
    Remedy,
    TakedownStatus,
    TrademarkStatus,
)
from ip_hub.domain.errors import Conflict, NotFound, TransitionNotAllowed, ValidationFailed
from ip_hub.domain.terms import term_in_days
from ip_hub.infrastructure.db.models import EnforcementCase, Evidence, Party, Takedown, Trademark
from ip_hub.infrastructure.storage import EvidenceStore

CASE_KINDS = frozenset({DeadlineKind.CLAIM_ANSWER})
TAKEDOWN_FLOW = {TakedownStatus.SENT: frozenset({TakedownStatus.REMOVED, TakedownStatus.REJECTED})}
ALLOWED_TYPES = frozenset({"application/pdf", "image/png", "image/jpeg", "text/html", "text/plain", "message/rfc822"})


@dataclass(frozen=True, slots=True)
class CaseInput:
    trademark_id: UUID
    infringer_name: str
    infringer_kind: PartyKind
    forum: Forum
    remedies: list[Remedy]


async def _holder_kind(uow: UnitOfWork, trademark: Trademark) -> PartyKind:
    owner = await uow.session.get(Party, trademark.owner_id)
    if owner is None:
        raise NotFound("Правообладатель не найден")
    return PartyKind(owner.kind)


async def create_case(uow: UnitOfWork, actor: Actor, data: CaseInput) -> EnforcementCase:
    trademark = await uow.owned(actor, Trademark, data.trademark_id, "Товарный знак")
    if trademark.status != TrademarkStatus.REGISTERED:
        raise ValidationFailed("Защита исключительного права возможна только для зарегистрированного знака")
    if not data.remedies:
        raise ValidationFailed("Укажите хотя бы одно требование")
    case = EnforcementCase(
        org_id=actor.org_id,
        trademark_id=trademark.id,
        infringer_name=data.infringer_name,
        infringer_kind=data.infringer_kind.value,
        forum=data.forum.value,
        remedies=sorted({r.value for r in data.remedies}),
        stage=CaseStage.DETECTED.value,
    )
    uow.session.add(case)
    await uow.session.flush()
    await uow.record(actor, "case.opened", case.id, {"trademark": str(trademark.id), "forum": data.forum.value})
    return case


async def escalate_alert(uow: UnitOfWork, actor: Actor, alert_id: UUID, data: CaseInput) -> EnforcementCase:
    alert, entry = await watch.get_alert(uow, actor, alert_id)
    if alert.status != AlertStatus.NEW:
        raise TransitionNotAllowed("Сигнал уже обработан")
    if alert.trademark_id != data.trademark_id:
        raise ValidationFailed("Сигнал относится к другому знаку")
    case = await create_case(uow, actor, data)
    alert.status = AlertStatus.ESCALATED.value
    alert.case_id = case.id
    await uow.record(actor, "alert.escalated", alert.id, {"case": str(case.id), "entry": entry.reference})
    return case


async def get_case(uow: UnitOfWork, actor: Actor, case_id: UUID) -> EnforcementCase:
    return await uow.owned(actor, EnforcementCase, case_id, "Дело")


async def list_cases(uow: UnitOfWork, actor: Actor, stage: CaseStage | None) -> list[EnforcementCase]:
    query = select(EnforcementCase).where(EnforcementCase.org_id == actor.org_id)
    if stage is not None:
        query = query.where(EnforcementCase.stage == stage.value)
    return await uow.all(query.order_by(EnforcementCase.created_at))


async def requirement(uow: UnitOfWork, case: EnforcementCase) -> rules.ClaimRequirement:
    trademark = await uow.session.get(Trademark, case.trademark_id)
    if trademark is None:
        raise NotFound("Товарный знак не найден")
    return rules.claim_requirement(
        await _holder_kind(uow, trademark),
        PartyKind(case.infringer_kind),
        Forum(case.forum),
        frozenset(Remedy(r) for r in case.remedies),
        case.claim_sent_on,
        case.claim_answer_days,
    )


async def send_claim(
    uow: UnitOfWork, actor: Actor, case_id: UUID, sent_on: date, contract_days: int | None
) -> tuple[EnforcementCase, rules.ClaimRequirement]:
    case = await get_case(uow, actor, case_id)
    if sent_on > uow.today():
        raise ValidationFailed("Дата направления претензии не может быть в будущем")
    rules.check_transition(
        CaseStage(case.stage), CaseStage.CLAIM_SENT, today=uow.today(), requirement=await requirement(uow, case)
    )
    case.claim_sent_on = sent_on
    case.claim_answer_days = contract_days
    case.stage = CaseStage.CLAIM_SENT.value
    req = await requirement(uow, case)
    planned = []
    if req.answer_term is not None:
        planned.append(
            docket.Planned(DeadlineKind.CLAIM_ANSWER, f"Ответ на претензию: {case.infringer_name}", req.answer_term)
        )
    else:
        planned.append(
            docket.Planned(
                DeadlineKind.CLAIM_ANSWER,
                f"Ответ на претензию (необязательную): {case.infringer_name}",
                term_in_days(sent_on, contract_days or rules.CLAIM_ANSWER_DAYS, rules.ART_1252_5_1),
            )
        )
    await docket.replace(uow, case.org_id, "case", case.id, planned, CASE_KINDS)
    await uow.record(actor, "case.claim_sent", case.id, {"sent_on": sent_on.isoformat(), "required": req.required})
    return case, req


async def record_refusal(uow: UnitOfWork, actor: Actor, case_id: UUID, received_on: date) -> EnforcementCase:
    case = await get_case(uow, actor, case_id)
    if case.claim_sent_on is None:
        raise ValidationFailed("Претензия ещё не направлялась")
    if received_on < case.claim_sent_on:
        raise ValidationFailed("Ответ не может быть получен раньше направления претензии")
    case.claim_refused = True
    await uow.record(actor, "case.claim_refused", case.id, {"received_on": received_on.isoformat()})
    return case


async def move_stage(
    uow: UnitOfWork, actor: Actor, case_id: UUID, target: CaseStage, compensation: Decimal | None
) -> EnforcementCase:
    case = await get_case(uow, actor, case_id)
    if target is CaseStage.CLAIM_SENT:
        raise ValidationFailed("Для направления претензии используйте отдельное действие")
    rules.check_transition(
        CaseStage(case.stage),
        target,
        today=uow.today(),
        requirement=await requirement(uow, case),
        claim_answered_with_refusal=case.claim_refused,
    )
    previous = case.stage
    case.stage = target.value
    if compensation is not None:
        case.compensation_claimed = compensation
    await uow.record(actor, "case.stage", case.id, {"from": previous, "to": target.value})
    return case


async def add_evidence(
    uow: UnitOfWork,
    actor: Actor,
    store: EvidenceStore,
    case_id: UUID,
    *,
    filename: str,
    content_type: str,
    content: bytes,
    captured_on: date,
    description: str | None,
    max_bytes: int,
) -> Evidence:
    case = await get_case(uow, actor, case_id)
    if CaseStage(case.stage) is CaseStage.CLOSED:
        raise TransitionNotAllowed("Дело закрыто")
    if not content:
        raise ValidationFailed("Пустой файл")
    if len(content) > max_bytes:
        raise ValidationFailed(f"Файл больше {max_bytes} байт")
    if content_type not in ALLOWED_TYPES:
        raise ValidationFailed(f"Тип файла {content_type} не поддерживается")
    if captured_on > uow.today():
        raise ValidationFailed("Дата фиксации не может быть в будущем")
    digest = hashlib.sha256(content).hexdigest()
    duplicate = await uow.session.execute(
        select(Evidence.id).where(Evidence.case_id == case.id, Evidence.sha256 == digest)
    )
    if duplicate.first() is not None:
        raise Conflict("Этот файл уже приобщён к делу")
    await store.put(content)
    item = Evidence(
        case_id=case.id,
        filename=filename[:255],
        content_type=content_type,
        sha256=digest,
        size=len(content),
        description=description,
        captured_on=captured_on,
        uploaded_by=actor.user_id,
    )
    uow.session.add(item)
    if CaseStage(case.stage) is CaseStage.DETECTED:
        case.stage = CaseStage.EVIDENCE.value
    await uow.session.flush()
    await uow.record(actor, "case.evidence_added", case.id, {"sha256": digest, "size": len(content)})
    return item


async def list_evidence(uow: UnitOfWork, actor: Actor, case_id: UUID) -> list[Evidence]:
    await get_case(uow, actor, case_id)
    return await uow.all(
        select(Evidence).where(Evidence.case_id == case_id).order_by(Evidence.created_at, Evidence.sha256)
    )


async def download_evidence(
    uow: UnitOfWork, actor: Actor, store: EvidenceStore, case_id: UUID, evidence_id: UUID
) -> tuple[Evidence, bytes]:
    await get_case(uow, actor, case_id)
    item = await uow.session.get(Evidence, evidence_id)
    if item is None or item.case_id != case_id:
        raise NotFound("Доказательство не найдено")
    try:
        content = await store.get(item.sha256)
    except KeyError as exc:
        raise NotFound("Файл отсутствует в хранилище") from exc
    if hashlib.sha256(content).hexdigest() != item.sha256:
        raise Conflict("Содержимое файла не совпадает с зафиксированным хешем")
    return item, content


async def manifest(uow: UnitOfWork, actor: Actor, case_id: UUID) -> dict[str, Any]:
    case = await get_case(uow, actor, case_id)
    items = [
        {
            "filename": e.filename,
            "sha256": e.sha256,
            "size": e.size,
            "content_type": e.content_type,
            "captured_on": e.captured_on.isoformat(),
        }
        for e in await list_evidence(uow, actor, case_id)
    ]
    body = {"case_id": str(case.id), "infringer": case.infringer_name, "items": items}
    canonical = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {**body, "manifest_sha256": hashlib.sha256(canonical.encode()).hexdigest()}


async def create_takedown(
    uow: UnitOfWork, actor: Actor, case_id: UUID, platform: str, url: str, sent_on: date
) -> Takedown:
    case = await get_case(uow, actor, case_id)
    if CaseStage(case.stage) is CaseStage.CLOSED:
        raise TransitionNotAllowed("Дело закрыто")
    if sent_on > uow.today():
        raise ValidationFailed("Дата обращения не может быть в будущем")
    item = Takedown(case_id=case.id, platform=platform, url=url, status=TakedownStatus.SENT.value, sent_on=sent_on)
    uow.session.add(item)
    await uow.session.flush()
    await uow.record(actor, "case.takedown_sent", case.id, {"platform": platform})
    return item


async def resolve_takedown(
    uow: UnitOfWork, actor: Actor, case_id: UUID, takedown_id: UUID, status: TakedownStatus, resolved_on: date
) -> Takedown:
    await get_case(uow, actor, case_id)
    item = await uow.session.get(Takedown, takedown_id)
    if item is None or item.case_id != case_id:
        raise NotFound("Обращение не найдено")
    if status not in TAKEDOWN_FLOW.get(TakedownStatus(item.status), frozenset()):
        raise TransitionNotAllowed(f"Переход {item.status} → {status} не допускается")
    if resolved_on < item.sent_on:
        raise ValidationFailed("Дата результата раньше даты обращения")
    item.status = status.value
    item.resolved_on = resolved_on
    await uow.record(actor, "case.takedown_resolved", case_id, {"status": status.value})
    return item


async def list_takedowns(uow: UnitOfWork, actor: Actor, case_id: UUID) -> list[Takedown]:
    await get_case(uow, actor, case_id)
    return await uow.all(select(Takedown).where(Takedown.case_id == case_id).order_by(Takedown.sent_on))
