#!/usr/bin/env python3
"""Resolve GitHub SAML identities in both directions.

  * login  -> SAML email   (the SAML ``NameID`` stored at link time)
  * email  -> login        (case-insensitive, matched server-side)

Some enterprises configure SSO and SCIM provisioning at the **organization**
level rather than the enterprise level (and not as GitHub-managed users). In
that setup the enterprise-level ``samlIdentityProvider`` is ``null``, so this
tool searches one or more organizations and returns the first SAML identity it
finds.

Token requirements (classic PAT):
  * ``read:org`` (or ``read:enterprise``) scope, AND
  * the token must be SSO-authorized for each org you search ("Configure SSO"
    next to the token at https://github.com/settings/tokens).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Optional

import requests

DEFAULT_BASE_URL = "https://api.github.com"

# Shared GraphQL fragment for the identity node we care about.
_NODE_FIELDS = """
  totalCount
  edges {
    node {
      user { login }
      samlIdentity { nameId }
      scimIdentity { username }
    }
  }
"""

QUERY_BY_LOGIN = f"""
query ($org: String!, $login: String!) {{
  organization(login: $org) {{
    samlIdentityProvider {{
      externalIdentities(login: $login, first: 1) {{{_NODE_FIELDS}}}
    }}
  }}
}}
"""

QUERY_BY_EMAIL = f"""
query ($org: String!, $email: String!) {{
  organization(login: $org) {{
    samlIdentityProvider {{
      externalIdentities(userName: $email, first: 1) {{{_NODE_FIELDS}}}
    }}
  }}
}}
"""


class LookupError(RuntimeError):
    """Raised when the GitHub API returns an unrecoverable error."""


def build_session(token: str) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        }
    )
    return session


def run_query(session: requests.Session, base_url: str, query: str, variables: dict) -> dict:
    resp = session.post(
        f"{base_url}/graphql",
        json={"query": query, "variables": variables},
    )
    if resp.status_code != 200:
        raise LookupError(f"HTTP {resp.status_code}: {resp.text}")

    body = resp.json()
    # SAML enforcement / scope problems can surface here even with HTTP 200.
    for err in body.get("errors") or []:
        print(f"GraphQL error: {err.get('message')}", file=sys.stderr)
    return body.get("data") or {}


def lookup_in_org(
    session: requests.Session,
    base_url: str,
    org: str,
    *,
    login: Optional[str] = None,
    email: Optional[str] = None,
) -> Optional[dict]:
    """Return the matched identity node for one org, or ``None``."""
    if (login is None) == (email is None):
        raise ValueError("Provide exactly one of 'login' or 'email'.")

    if login is not None:
        query, variables = QUERY_BY_LOGIN, {"org": org, "login": login}
    else:
        query, variables = QUERY_BY_EMAIL, {"org": org, "email": email}

    data = run_query(session, base_url, query, variables)
    org_data = data.get("organization") or {}
    idp = org_data.get("samlIdentityProvider")
    if idp is None:
        print(
            f"  [{org}] no SAML provider visible "
            "(token may lack SSO authorization or read:org for this org).",
            file=sys.stderr,
        )
        return None

    edges = idp["externalIdentities"]["edges"]
    return edges[0]["node"] if edges else None


def search_orgs(
    session: requests.Session,
    base_url: str,
    orgs: list,
    *,
    login: Optional[str] = None,
    email: Optional[str] = None,
):
    """Search orgs in order; return ``(org, node)`` for the first match."""
    for org in orgs:
        node = lookup_in_org(session, base_url, org, login=login, email=email)
        if node:
            return org, node
    return None, None


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="saml-lookup",
        description="Resolve GitHub SAML identities (login <-> SAML email).",
    )
    parser.add_argument(
        "query",
        help="A GitHub login or a SAML email. Inputs containing '@' are "
        "treated as emails (email -> login); otherwise as logins "
        "(login -> SAML email).",
    )
    parser.add_argument(
        "-o",
        "--org",
        action="append",
        dest="orgs",
        metavar="ORG",
        help="Org login to search (repeatable). May also be set via the "
        "SAML_LOOKUP_ORGS environment variable (comma-separated).",
    )
    parser.add_argument(
        "-t",
        "--token",
        default=os.environ.get("GITHUB_TOKEN"),
        help="GitHub PAT. Defaults to the GITHUB_TOKEN environment variable.",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("GITHUB_API_URL", DEFAULT_BASE_URL),
        help="GitHub API base URL (override for GHES).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the result as JSON instead of a formatted block.",
    )
    args = parser.parse_args(argv)

    if not args.token:
        parser.error("No token provided. Use --token or set GITHUB_TOKEN.")

    if not args.orgs:
        env_orgs = os.environ.get("SAML_LOOKUP_ORGS", "")
        args.orgs = [o.strip() for o in env_orgs.split(",") if o.strip()]
    if not args.orgs:
        parser.error(
            "No orgs specified. Use --org (repeatable) or set SAML_LOOKUP_ORGS."
        )
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    session = build_session(args.token)

    is_email = "@" in args.query
    kwargs = {"email": args.query} if is_email else {"login": args.query}

    try:
        found_org, node = search_orgs(session, args.base_url, args.orgs, **kwargs)
    except LookupError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not node:
        kind = "login" if is_email else "SAML email"
        print(
            f"No {kind} found for '{args.query}' in: {', '.join(args.orgs)}.",
            file=sys.stderr,
        )
        return 1

    result = {
        "org": found_org,
        "login": (node.get("user") or {}).get("login"),
        "saml_email": (node.get("samlIdentity") or {}).get("nameId"),
        "scim_username": (node.get("scimIdentity") or {}).get("username"),
    }

    if args.json:
        print(json.dumps(result, indent=2))
        return 0

    print(f"login:         {result['login']}")
    print(f"org:           {result['org']}")
    print(f"SAML email:    {result['saml_email']}")
    if result["scim_username"]:
        print(f"SCIM username: {result['scim_username']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
