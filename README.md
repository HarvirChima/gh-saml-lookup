# gh-saml-lookup

> Resolve GitHub SAML identities in **both directions** — map a login to its
> SAML email, or a SAML email back to its login.

<p align="left">
  <img alt="Python" src="https://img.shields.io/badge/python-3.8%2B-blue.svg">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green.svg">
  <img alt="Status" src="https://img.shields.io/badge/status-stable-brightgreen.svg">
</p>

A tiny, dependency-light CLI for looking up the SAML identity GitHub stored for
a user at SSO link time (the SAML `NameID`).

```text
$ saml-lookup octocat
login:         octocat
org:           ExampleOrg
SAML email:    octocat@example.com
SCIM username: octocat@example.com
```

---

## Features

- **Bidirectional** — login -> SAML email *and* email -> login.
- **Auto-detecting** — inputs containing `@` are treated as emails; everything
  else is treated as a login. No subcommands to remember.
- **Multi-org search** — checks each org in order and returns the first match.
- **Server-side filtering** — uses the `login:` / `userName:` filters, so there
  is no need to paginate the full identity list.
- **JSON output** — add `--json` for scripting and pipelines.
- **GHES-friendly** — point at any GitHub API with `--base-url`.

## Installation

```bash
# From a clone
git clone https://github.com/HarvirChima/gh-saml-lookup.git
cd gh-saml-lookup
pip install .            # installs the `saml-lookup` command

# …or just run the script directly
pip install -r requirements.txt
python saml_lookup.py --help
```

## Usage

```bash
export GITHUB_TOKEN=ghp_xxx

# login -> SAML email
saml-lookup <github-login> -o ExampleOrg

# SAML email -> login (anything with an '@' is treated as an email)
saml-lookup user@example.com -o ExampleOrg

# Search multiple orgs in order (-o is repeatable); first match wins
saml-lookup <github-login> -o ExampleOrg -o example-sandbox

# Machine-readable output
saml-lookup user@example.com -o ExampleOrg --json
```

```json
{
  "org": "ExampleOrg",
  "login": "octocat",
  "saml_email": "octocat@example.com",
  "scim_username": "octocat@example.com"
}
```

### Configuration

| Setting   | Flag         | Environment variable | Default                          |
| --------- | ------------ | -------------------- | -------------------------------- |
| Token     | `--token`    | `GITHUB_TOKEN`       | _required_                       |
| Orgs      | `--org`      | `SAML_LOOKUP_ORGS`   | _required_ (one or more)         |
| API URL   | `--base-url` | `GITHUB_API_URL`     | `https://api.github.com`         |

`SAML_LOOKUP_ORGS` is a comma-separated list, e.g.
`export SAML_LOOKUP_ORGS="ExampleOrg,example-sandbox"`.

## Token requirements (classic PAT)

- `read:org` (or `read:enterprise`) scope, **and**
- the token must be **SSO-authorized** for each org you search — use
  "Configure SSO" next to the token at
  <https://github.com/settings/tokens>.

The `samlIdentity` object has been readable with `read:*` scopes since
2023-03-30.

## How SSO is configured here

Some enterprises configure SSO and SCIM provisioning at the **organization**
level rather than the enterprise level (and not as GitHub-managed users). In
that setup the enterprise-level `samlIdentityProvider` is `null`, so this tool
searches one or more organizations and returns the first SAML identity it finds.

## Notes

- `nameId` is the SAML `NameID` GitHub recorded at link time — for most IdPs
  this is the user's email address.
- Email lookups (`userName:`) match server-side and are **case-insensitive**.
- Exit codes: `0` success · `1` no match found · `2` API/HTTP error.

## License

[MIT](LICENSE)
