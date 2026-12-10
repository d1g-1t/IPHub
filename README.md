# IPHub

Intellectual-property portfolio for a law firm or an in-house legal department: trademarks, patents, licences, similarity monitoring and enforcement. Deadlines and fees are computed from Part Four of the Civil Code and the Rospatent fee schedule; every computation returns the norm it rests on.

---

## What this is

IP deadlines are scattered across articles and counted differently: trademark renewal in the last year of the term plus six grace months, patent annuities due on the filing anniversary, three years to restore a patent, three months to answer an examination request, thirty days after a cease-and-desist letter. Missing one of them ends the right or closes the path to court. A spreadsheet has no production-calendar shift, no check that a licence contains the essential terms, and no link from an infringement watch to pre-trial work.

- **Trademarks.** Application, registration, renewal (the window in ст. 1491 ГК РФ, a 6-month grace period, fees 2.23 / 2.22 / 2.25), examination requests and response periods (ст. 1497, 1499, 1500), proof of use and the risk of early termination for non-use (ст. 1486), and an event timeline.
- **Patents** (invention, utility model, industrial design). Term of protection (ст. 1363), an annuity schedule with "on time / grace / restoration" bands (ст. 1399, 1400), patent status on a given date, and an open-licence discount of 50%.
- **Licences.** A pre-signature check of the contract (ст. 1235, 1489, 1232): written form, manners of use, the list of goods, default territory and term, a term longer than the exclusive right, a royalty-free exclusive licence between commercial organisations, the remuneration clause, and mandatory state registration.
- **Docket.** One deadline register with idempotent sync. A Celery job moves overdue deadlines to `OVERDUE` and lapses trademarks whose term has ended.
- **Watch.** Import of a publication and domain feed, similarity screening (transliteration, a phonetic skeleton, Nice-class overlap) and alerts that escalate into a matter.
- **Enforcement.** Infringement matters with a state machine, a cease-and-desist letter and a pre-trial check (п. 5.1 ст. 1252), a compensation calculator (ст. 1515, 1252.1), an evidence store addressed by SHA-256 with a manifest, and platform notices (ч. 6 ст. 7 Закона № 289-ФЗ).
- **Calculators without authentication.** Nine `POST /api/v1/calc/*` endpoints for a quick calculation when you are not keeping a portfolio.

The domain layer does not depend on the database or HTTP. A domain error carries the text and the legal basis and is mapped to an HTTP status (422, 409, 404, 401, 403).

Deadlines follow ст. 191–193 ГК РФ: the period starts the next day, ends on the corresponding day of the month or year (or on the last day of the month), and moves to the next working day on the 2025–2027 production calendar.

Multi-tenant: every row belongs to an organisation. Roles are `ADMIN`, `ATTORNEY`, `PARALEGAL`, `VIEWER`.

The audit table records events and has no cryptographic chain; that chain already exists in neighbouring portfolio projects and is not duplicated here. Background work is Celery beat plus a Redis `SET NX` lock, so several workers do not run the same job in parallel.

Stack: Python 3.14, FastAPI 0.143, Pydantic 2.14, SQLAlchemy 2.1 + asyncpg, Alembic 1.20, Celery 5.6, Redis 8, PostgreSQL 17, pyseto, rapidfuzz, structlog, uv, ruff, pytest + hypothesis.

---

## Architecture at a glance

```
src/ip_hub/
  domain/          pure functions: deadlines, calendar, fees, marks, patents, licences, enforcement, similarity, INN/OGRN
  application/     use cases over a UnitOfWork: portfolio, docket, licences, watch, matters, analytics, background jobs
  infrastructure/  SQLAlchemy 2 async (models, sessions), evidence store, Celery worker
  api/             FastAPI: schemas, error mapping, roles, routers
  core/            settings, clock, structlog, PASETO v4.local + bcrypt
migrations/        Alembic
scripts/           fictitious demo data
```

---

## Quick start

### Prerequisites

- Docker + Docker Compose v2
- `make`
- `curl`

### Go

```bash
git clone <this-repo> IPHub && cd IPHub
make setup
```

One command creates `.env` (secrets generated), builds images, starts the stack, applies migrations and waits for health.

| What | URL |
|------|-----|
| API | http://127.0.0.1:20700 |
| Docs | http://127.0.0.1:20700/docs |
| Health | http://127.0.0.1:20700/api/v1/health |

Demo data: `make seed`. Password is `IPHUB_SEED_PASSWORD`, or the seed script prints one when that variable is unset.

| Email | Role |
|-------|------|
| demo-admin@example.com | admin |
| demo-attorney@example.com | attorney |
| demo-paralegal@example.com | paralegal |
| demo-viewer@example.com | viewer |

Unauthenticated calculator:

```bash
curl -s http://127.0.0.1:20700/api/v1/calc/trademark-renewal -H 'content-type: application/json' \
  -d '{"expiry":"2026-12-05","filed_on":"2016-12-05","classes":[{"number":3},{"number":5}]}'
```

---

## Non-standard ports (intentional)

| Service | Host port | Notes |
|---------|-----------|-------|
| API | **20700** | published on `127.0.0.1` (container listens on 8000) |
| PostgreSQL | **20701** | only via `docker-compose.debug.yml` |
| Redis | **20702** | only via `docker-compose.debug.yml` |

Postgres and Redis are not published by default, so this stack can sit next to other portfolio projects. Override via `*_HOST_PORT` in `.env`.

```bash
docker compose -f docker-compose.yml -f docker-compose.debug.yml up -d
```

---

## Make targets

| Target | Purpose |
|--------|---------|
| `make setup` | Full install from a fresh clone |
| `make up` / `make down` | Start / stop the stack (data kept) |
| `make logs` / `make ps` | Tail logs (`make logs s=api`) / show status |
| `make migrate` / `make seed` | Migrations / demo data |
| `make check-migrations` | `alembic check` |
| `make test` / `make lint` | Containerised pytest on Postgres + Redis / ruff |
| `make fmt` | `ruff format` and `ruff check --fix` |
| `make shell` | Shell in the API container |
| `make clean` | Remove containers, volumes and local images for this project |
| `make local-install` / `local-test` / `local-lint` | Host-side uv workflow |

---

## API overview

65 endpoints. Authenticated routes use PASETO v4.local. The nine `/api/v1/calc/*` routes are open. OpenAPI is at `/docs`.

| Area | Paths under `/api/v1` |
|------|------------------------|
| System | `health`, `auth/login`, `auth/me`, `users`, `reference/calendar/{year}`, `audit` |
| Calculators | `calc/trademark-fees`, `trademark-renewal`, `patent-fees`, `patent-maintenance`, `compensation`, `claim-requirement`, `office-action-term`, `non-use`, `similarity` |
| Trademarks | `parties`, `trademarks` CRUD, `registration`, `status`, `renewals`, `office-actions` (+ `answer`), `use-evidence`, `non-use-risk`, `non-use-proposals`, `timeline`, `licenses` |
| Patents | `patents` CRUD, `maintenance`, `payments` |
| Licences | `licenses/check`, CRUD, `registration`, `termination` |
| Docket and analytics | `deadlines`, `deadlines/{id}/close`, `analytics/portfolio`, `analytics/fee-forecast` |
| Watch | `watch/feed`, `watch/alerts`, `dismiss`, `escalate` |
| Matters | `cases` CRUD, `claim`, `claim/refusal`, `stage`, `evidence` (+ `content`), `manifest`, `takedowns` |

---

## Testing

```bash
make lint
make test          # pytest in Compose against Postgres + Redis
make local-test    # host uv; unit and API tests use in-memory SQLite
```

Integration tests need `IPHUB_TEST_DATABASE_URL` and `IPHUB_TEST_REDIS_URL` (see `.env.example`). `make test` sets them on the Compose network. A host run against the debug overlay uses Postgres **20701** and Redis **20702**.

- 144 tests, 98% branch coverage.
- Hypothesis properties: deadline arithmetic, weekend shifts, fees, the patent-maintenance schedule, the trademark renewal window.
- Integration tests on real PostgreSQL and Redis: a full scenario through the API, `alembic upgrade` / `check` / `downgrade`, and contention on the job lock.
- Unit and API tests run on in-memory SQLite and need no external services.

---

## Limitations

- No FIPS / Rospatent integration. Statuses and publications are entered by hand or imported as a feed.
- Designation similarity is a screen only. Whether marks are confusingly similar, including graphic and semantic similarity and the homogeneity of the goods, is a lawyer's conclusion.
- Transitional rules of Закон № 214-ФЗ are not automated. For infringements before 04.01.2026 the compensation calculator returns a warning.
- The trademark renewal window opens on the day after the date one year before expiry (a conservative reading of "the last year of the right").
- Extension of a patent for a medicine, pesticide or agrochemical (п. 2 ст. 1363) is entered manually in months. The six-month period for filing that application is not enforced.
- The three-year patent restoration period (ст. 1400) is counted from the end of the grace period for payment. That is a reading of "the period for paying the patent fee" that takes п. 10 of the Fee Regulation into account.
- Закон № 289-ФЗ sets no period for considering a right-holder's application, so a platform response deadline is not calculated.
- Patent-infringement compensation (ст. 1406.1) is not modelled. The calculator covers trademarks only.
- A cease-and-desist letter can be sent only after evidence is fixed: the transition `DETECTED → CLAIM_SENT` is forbidden.
- Calculators are open without authentication. Production needs rate limiting on a proxy.
- The Docker image is described. It was not built in the development environment of this version; the application was checked by running it with uv (uvicorn, a Celery worker with beat, PostgreSQL 17, Redis).
- The production calendar is hardcoded for 2025–2027. Other years use only weekends and the holidays in ст. 112 ТК РФ, and the answer is marked preliminary.

### Relation to other portfolio projects

- The deadline engine under ст. 191–193 with a production calendar is the same approach as DisputeLifecycle, applied here to IP periods.
- The pre-trial letter (п. 5.1 ст. 1252) is a special case of the pre-trial procedure in DisputeLifecycle.
- The SHA-256 evidence store is a simplified form. An immutable HMAC-chained journal lives in SecureDocumentationVault and is not duplicated here.

---

## Legal basis

Texts checked on 16.10.2026 against ConsultantPlus: ГК РФ часть четвёртая в ред. от 23.07.2025 (with amendments in force from 04.01.2026); часть первая — ст. 191–193. Case law is not cited.

- **ст. 1491 п. 1–2**: «Исключительное право на товарный знак действует в течение десяти лет с даты подачи заявки…»; «…может быть продлен на десять лет по заявлению правообладателя, поданному в течение последнего года действия этого права»; «По ходатайству правообладателя ему может быть предоставлено шесть месяцев по истечении срока действия исключительного права на товарный знак для подачи указанного заявления».
- **ст. 1486 п. 1, 3**: termination «вследствие неиспользования товарного знака непрерывно в течение трех лет»; «Предложение заинтересованного лица может быть направлено правообладателю не ранее чем по истечении трех лет с даты государственной регистрации товарного знака»; two months to reply, then an action «в тридцатидневный срок»; «Новое предложение … не ранее чем по истечении трехмесячного срока со дня направления предыдущего предложения»; «Бремя доказывания использования товарного знака лежит на правообладателе».
- **ст. 1497 п. 4**: additional materials «в течение трех месяцев со дня направления … соответствующего запроса или копий противопоставленных заявке материалов при условии, что данные копии были запрошены заявителем в течение двух месяцев»; the period may be extended by no more than six months.
- **ст. 1499 п. 3**: a response to the examination-results notice — six months.
- **ст. 1500 п. 1**: an opposition — four months from the date the decision or the copies of the cited materials were sent.
- **ст. 1512 п. 2 пп. 1–2**: grounds and periods for challenging the grant of protection.
- **ст. 1363 п. 1–3**: 20 years for an invention, 10 years for a utility model, 5 years for an industrial design; a design «может быть неоднократно продлен на пять лет, но в целом не более чем на двадцать пять лет»; a medicine extension «не более чем на пять лет».
- **ст. 1399**: a patent lapses early «при неуплате в установленный срок патентной пошлины за поддержание патента … в силе — по истечении установленного срока для уплаты».
- **ст. 1400 п. 1, 3**: «Ходатайство о восстановлении действия патента может быть подано … в течение трех лет со дня истечения срока уплаты патентной пошлины, но до истечения предусмотренного настоящим Кодексом срока действия патента»; the right of prior use after restoration.
- **ст. 1235 п. 2–6**: written form on pain of invalidity; the default territory is the whole of the Russian Federation; «Срок, на который заключается лицензионный договор, не может превышать срок действия исключительного права»; an indefinite term is five years; «В случае прекращения исключительного права лицензионный договор прекращается»; a contract for consideration with no remuneration clause «считается незаключенным»; п. 5.1 prohibits a royalty-free exclusive licence for the whole world and the whole term between commercial organisations.
- **ст. 1489 п. 1.1–2**: the list of goods is an essential term; the licensor controls quality.
- **ст. 1232 п. 2, 6**: state registration of a grant of right; if it is skipped, the grant «считается несостоявшимся».
- **ст. 1252 п. 1, 1.1, 5.1**: «Нарушением исключительного права признается незаконное использование одного результата … каким-либо одним способом»; a pre-trial letter is mandatory before a claim for damages or compensation between legal entities and individual entrepreneurs in a commercial court; the action lies «в случае полного или частичного отказа удовлетворить претензию либо неполучения ответа на нее в тридцатидневный срок»; «Не требуется предъявления правообладателем претензии до предъявления им требования, указанного в подпунктах 1, 2, 4 и 5 пункта 1».
- **ст. 1252.1 п. 4, 7** (introduced by Закон № 214-ФЗ от 07.07.2025, in force from 04.01.2026): one infringing carrier is one infringement; a good-faith entrepreneur — from 10 thousand to 500 thousand rubles.
- **ст. 1515 п. 4**: compensation «от десяти тысяч до десяти миллионов рублей», twice the value of the infringing goods, or twice the value of the right of use.
- **ст. 191–193 ГК РФ**: start and end of periods, shift to a working day.
- **Положение о патентных и иных пошлинах** (ПП РФ от 10.12.2008 № 941 в ред. ПП РФ от 23.09.2025 № 1459, in force from 04.10.2025): codes 1.1–1.18 (applications and grant), 1.20 (keeping patents in force), 2.1–2.28 (trademarks), 3.2, 3.10–3.11 (registration of a disposition); п. 9–11 — extra periods; п. 20 — open licence.
- **Production calendars**: ПП РФ № 1335 (2025), № 1466 (2026), № 1187 от 17.09.2026 (2027).
- **Закон № 289-ФЗ от 31.07.2025 «Об отдельных вопросах регулирования платформенной экономики…»** (in force from 01.10.2026, ст. 23), ч. 6 ст. 7: the right holder «вправе обратиться к оператору с заявлением о прекращении размещения на посреднической цифровой платформе информации, нарушающей такое исключительное право».

---

## License

MIT. Organisations, trademark and patent numbers, ИНН and ОГРН in the demo data and tests are fictitious; the ИНН / ОГРН checksums are valid.
