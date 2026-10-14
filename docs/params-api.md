# Xtend parameter and reset API

Source: captured from the device by the owner on 2026-10-14 (firmware V1.20-).
The paths are in `custom_components/intergas_xtend/const.py`; the client is
`custom_components/intergas_xtend/api.py`. The status endpoint is described in
`docs/stats-mapping.md`.

## Calls

| Call | Method and path | Body | Auth |
|------|-----------------|------|------|
| Log in | `POST /api/auth` | `{"code": "15"}` | no |
| Read parameters | `GET /api/params/values` | none | no |
| Write parameters | `POST /api/params/values` | `{"params": {"P046": 0}}` | cookie |
| Reset notification | `POST /api/reset/warning` | `{"code": 82}` | no |

### Log in

`POST /api/auth` with the service code returns:

```json
{"token": "<token>", "role": "SERVICE"}
```

`15` is the default service code from the Xtend installer manual (owner
decision, 2026-10-14). It is `SERVICE_CODE` in `const.py`.

### Auth cookie

Authenticated requests send one cookie:

```
Cookie: auth=<token><role>
```

The token and the role are joined without a separator, for example
`auth=<token>SERVICE` (confirmed by the owner). The client keeps this value in
memory only. It is never logged, and no real token may be stored in docs,
fixtures or diagnostics.

When a write gets HTTP 401 or 403, the client logs in once more and retries
once. A second refusal raises `XtendAuthError`.

### Read parameters

`GET /api/params/values` returns all parameters:

```json
{"params": {"P000": 1, "P001": 0, "...": 0}}
```

No cookie is needed (the owner tested it in an incognito browser,
2026-10-14). The owner's capture has P000 to P255 without P141, P143, P145 and
P147. There is no filter: the owner tested `?params=` and `?fields=` and
neither works.

### Write parameters

`POST /api/params/values` with `{"params": {...}}` and the auth cookie.

### Reset notification

`POST /api/reset/warning` with the notification number as an integer, for
example `{"code": 82}` for n082. No auth: it works from the summary page
(confirmed by the owner).

## Parameters in use

| Parameter | Meaning | Values |
|-----------|---------|--------|
| P046 | DHW tank (warmwatervat) | 1 = on, 0 = off (owner, 2026-10-14) |

## Not confirmed

- How long a token stays valid. The client does not know and re-logs in on
  401 or 403.
- Which status the device returns for an expired or missing cookie. The
  client assumes 401 or 403.
- What the write and reset calls return in the body. The client only checks
  for HTTP 200.
- Whether a write with more than one parameter works. The integration only
  writes one parameter at a time.
