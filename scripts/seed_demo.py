import asyncio
import os
import secrets
from datetime import date

from sqlalchemy import select

from ip_hub.application import enforcement, licensing, portfolio, watch
from ip_hub.application.context import Actor, UnitOfWork
from ip_hub.core.clock import moscow_date
from ip_hub.core.config import get_settings
from ip_hub.core.security import hash_password
from ip_hub.domain.enums import (
    FeedSource,
    Forum,
    MarkForm,
    OfficeActionKind,
    PartyKind,
    PatentKind,
    Remedy,
    UserRole,
)
from ip_hub.domain.fees import NiceClass
from ip_hub.domain.identifiers import complete_inn10, complete_ogrn13
from ip_hub.infrastructure.container import build_container
from ip_hub.infrastructure.db.models import Organization, User

ADMIN_EMAIL = "demo-admin@example.com"


async def main() -> None:
    settings = get_settings()
    container = build_container(settings)
    password = os.environ.get("IPHUB_SEED_PASSWORD") or secrets.token_urlsafe(12)
    async with container.session_factory() as session:
        if (await session.execute(select(User.id).where(User.email == ADMIN_EMAIL))).first() is not None:
            print("Демо-данные уже загружены")
            await container.close()
            return
        org = Organization(name="Демо-бюро (вымышленное)")
        session.add(org)
        await session.flush()
        users = {}
        for role in UserRole:
            user = User(
                org_id=org.id,
                email=f"demo-{role.value.lower()}@example.com",
                password_hash=hash_password(password),
                role=role.value,
            )
            session.add(user)
            await session.flush()
            users[role] = user
        actor = Actor(users[UserRole.ADMIN].id, org.id, UserRole.ADMIN)
        uow = UnitOfWork(session, moscow_date)
        holder = await portfolio.create_party(
            uow,
            actor,
            "ООО «Лумиора-Демо»",
            PartyKind.LEGAL_ENTITY,
            True,
            complete_inn10("000000001"),
            complete_ogrn13("100000000001"),
        )
        licensee = await portfolio.create_party(
            uow,
            actor,
            "ООО «Северный ветер-Демо»",
            PartyKind.LEGAL_ENTITY,
            True,
            complete_inn10("000000002"),
            complete_ogrn13("100000000002"),
        )
        renewal_due = await portfolio.create_trademark(
            uow,
            actor,
            owner_id=holder.id,
            designation="Лумиора",
            form=MarkForm.WORD,
            classes=[NiceClass(3, 6), NiceClass(35, 2)],
            filing_date=date(2016, 12, 5),
            application_number="9016000001",
            collective=False,
        )
        await portfolio.register_trademark(
            uow,
            actor,
            renewal_due.id,
            registration_number="9000001",
            registration_date=date(2018, 3, 1),
            publication_date=date(2018, 3, 1),
        )
        await portfolio.add_use_evidence(
            uow, actor, renewal_due.id, date(2026, 6, 1), 3, "Вымышленная товарная накладная"
        )
        unused = await portfolio.create_trademark(
            uow,
            actor,
            owner_id=holder.id,
            designation="Велмарис",
            form=MarkForm.COMBINED,
            classes=[NiceClass(43, 3)],
            filing_date=date(2019, 4, 10),
            application_number="9019000002",
            collective=False,
        )
        await portfolio.register_trademark(
            uow,
            actor,
            unused.id,
            registration_number="9000002",
            registration_date=date(2020, 2, 3),
            publication_date=date(2020, 2, 3),
        )
        pending = await portfolio.create_trademark(
            uow,
            actor,
            owner_id=holder.id,
            designation="Лумиора Про",
            form=MarkForm.WORD,
            classes=[NiceClass(9, 4)],
            filing_date=date(2025, 11, 20),
            application_number="9025000003",
            collective=False,
        )
        await portfolio.add_office_action(
            uow,
            actor,
            pending.id,
            kind=OfficeActionKind.REQUEST_FOR_MATERIALS,
            sent_on=date(2026, 9, 14),
            copies_requested_on=None,
            copies_sent_on=None,
            extension_months=0,
        )
        await portfolio.create_patent(
            uow,
            actor,
            owner_id=holder.id,
            title="Способ демонстрационной фильтрации данных",
            kind=PatentKind.INVENTION,
            filing_date=date(2021, 8, 2),
            application_number="9021100001",
            patent_number="9999001",
            grant_date=date(2023, 1, 10),
            paid_through_year=5,
            design_renewals=0,
            extension_months=0,
            open_license_published_on=None,
        )
        await portfolio.create_patent(
            uow,
            actor,
            owner_id=holder.id,
            title="Демонстрационный держатель",
            kind=PatentKind.UTILITY_MODEL,
            filing_date=date(2022, 3, 1),
            application_number="9022100002",
            patent_number="9999002",
            grant_date=date(2022, 10, 1),
            paid_through_year=5,
            design_renewals=0,
            extension_months=0,
            open_license_published_on=None,
        )
        record, _ = await licensing.create_license(
            uow,
            actor,
            {
                "licensor_id": holder.id,
                "licensee_id": licensee.id,
                "trademark_ids": [renewal_due.id],
                "patent_ids": [],
                "concluded_on": date(2026, 8, 1),
                "written": True,
                "exclusive": False,
                "territory": "Российская Федерация",
                "worldwide": False,
                "ends_on": date(2029, 8, 1),
                "royalty": "PERCENT",
                "royalty_terms_specified": True,
                "methods_of_use": ["на товарах, этикетках и упаковке"],
                "licensed_classes": [3],
                "quality_control": True,
            },
        )
        await licensing.register_license(uow, actor, record.id, "РД9000001", date(2026, 9, 20))
        await watch.import_feed(
            uow,
            actor,
            [
                watch.FeedItem(
                    FeedSource.BULLETIN, "9026000101", "LUMIORA", [3], "ООО «Копия-Демо»", date(2026, 10, 1)
                ),
                watch.FeedItem(FeedSource.MARKETPLACE, "demo-sku-1", "Люмиора крем", [3], None, date(2026, 10, 5)),
                watch.FeedItem(FeedSource.DOMAIN, "lumiora-demo.example", "lumiora", [], None, date(2026, 10, 6)),
            ],
        )
        await watch.run_matching(uow, org.id, settings.watch_threshold)
        await enforcement.create_case(
            uow,
            actor,
            enforcement.CaseInput(
                trademark_id=renewal_due.id,
                infringer_name="ООО «Копия-Демо»",
                infringer_kind=PartyKind.LEGAL_ENTITY,
                forum=Forum.ARBITRAZH,
                remedies=[Remedy.INJUNCTION, Remedy.COMPENSATION],
            ),
        )
        await session.commit()
    await container.close()
    print(f"Демо-организация создана. Вход: {ADMIN_EMAIL}")
    if "IPHUB_SEED_PASSWORD" not in os.environ:
        print(f"Сгенерированный пароль: {password}")


if __name__ == "__main__":
    asyncio.run(main())
