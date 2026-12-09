#!/usr/bin/env python3
"""Génère les cartes SVG du profil (thèmes clair et sombre) dans assets/.

- Sans STATS_TOKENS : réutilise assets/languages.json (aucun appel réseau).
- Avec STATS_TOKENS (GitHub, un jeton lecture seule par ligne) et/ou GITLAB_TOKEN
  (gitlab.com, scope read_api) : recalcule la répartition des langages sur tous
  les dépôts accessibles, privés inclus. Seuls des pourcentages agrégés sont
  écrits, jamais de nom de dépôt.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
LANG_CACHE = ASSETS / "languages.json"
API = "https://api.github.com"
GITLAB_API = "https://gitlab.com/api/v4"

Theme = dict[str, str]
Langs = list[tuple[str, float]]
Bytes = dict[str, dict[str, float]]  # dépôt -> langage -> octets

THEMES: dict[str, Theme] = {
    "light": {
        "bg": "#ffffff",
        "surface": "#f6f8fa",
        "border": "#d0d7de",
        "text": "#1f2328",
        "muted": "#59636e",
        "accent": "#0f9d74",
    },
    "dark": {
        "bg": "#0d1117",
        "surface": "#161b22",
        "border": "#30363d",
        "text": "#e6edf3",
        "muted": "#9198a1",
        "accent": "#3ddc97",
    },
}

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"

PROFILE = {
    "name": "Mayeul Boeri",
    "tagline": "Infra · réseau · DevSecOps",
    "pitch": "Je conçois, automatise et sécurise mon infra, de l'hyperviseur Proxmox au cluster K8s.",
    "facts": [
        ("lieu", "France"),
        ("terrain", "IaC · réseau · CI/CD"),
        ("labo", "homelab Proxmox, 24/7"),
    ],
}

# Deux colonnes : infra à gauche, réseau/sécu/outillage à droite.
STACK = [
    [
        ("virtu", ["Proxmox VE", "KVM", "LXC", "cloud-init"]),
        ("IaC", ["Terraform", "Ansible"]),
        ("conteneurs", ["Docker", "Kubernetes", "GitOps"]),
        ("observ.", ["Prometheus", "Grafana", "Loki", "Gatus"]),
        ("CI/CD", ["GitLab CI", "GitHub Actions"]),
    ],
    [
        ("réseau", ["OPNsense", "WireGuard", "VXLAN", "Unbound"]),
        ("bordure", ["Cloudflare Tunnel", "Traefik", "TLS"]),
        ("identité", ["Authentik", "SSO OIDC"]),
        ("sécu", ["SOPS + age", "Trivy", "gitleaks", "cosign"]),
        ("code", ["Python", "Bash", "Rust", "TypeScript"]),
    ],
]

PROJECTS = [
    ("MayHomelab", "Terraform · Ansible", "Mon infra en code : Proxmox, OPNsense, Traefik, Authentik."),
    ("MayGitOps", "Rust · K8s · GitOps", "Plateforme maison qui déploie les images signées sur le cluster."),
    ("MayNtfier", "ntfy auto-hébergé", "Messages de soutien et appels à l'aide entre deux téléphones."),
    ("MayScamDetector", "TypeScript · extension", "Note la fiabilité d'une boutique en ligne pendant qu'on navigue."),
    ("MayParent", "Kotlin · Android", "Contrôle parental réciproque entre deux téléphones."),
    ("Sites vitrines", "Vue · Python", "Sites sur mesure, hébergés derrière Traefik."),
]

W = 840


# ---------- primitives SVG ----------


def text(
    x: float,
    y: float,
    s: str,
    *,
    size: float = 13,
    fill: str = "text",
    weight: int = 400,
    font: str = SANS,
    anchor: str = "start",
    t: Theme | None = None,
    extra: str = "",
) -> str:
    color = t[fill] if t and fill in t else fill
    return (
        f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" font-weight="{weight}" '
        f'fill="{color}" text-anchor="{anchor}"{extra}>{escape(s)}</text>'
    )


def card(w: int, h: int, t: Theme, body: str, title: str | None = None) -> str:
    head = ""
    if title:
        head = f'<circle cx="28" cy="29" r="4" fill="{t["accent"]}"/>' + text(
            40, 33, title.upper(), size=11, fill="muted", font=MONO, weight=600, t=t, extra=' letter-spacing="1.2"'
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img">'
        f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="12" fill="{t["bg"]}" stroke="{t["border"]}"/>'
        f"{head}{body}</svg>\n"
    )


def text_width(s: str, size: float) -> float:
    # Estimation suffisante pour du sans-serif : ~0.56 em par caractère.
    return len(s) * size * 0.56


def wrap(s: str, max_chars: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in s.split():
        if cur and len(cur) + 1 + len(word) > max_chars:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    return [*lines, cur] if cur else lines


# ---------- cartes ----------


def hero(t: Theme) -> str:
    p = PROFILE
    body = [
        f'<rect x="0" y="28" width="4" height="94" fill="{t["accent"]}"/>',
        text(32, 44, "$ whoami", size=12, fill="accent", font=MONO, t=t),
        text(32, 80, p["name"], size=32, weight=700, t=t),
        text(32, 106, p["tagline"], size=15, fill="muted", t=t),
        text(32, 130, p["pitch"], size=13.5, t=t),
    ]
    for i, (k, v) in enumerate(p["facts"]):
        y = 66 + i * 24
        body.append(text(560, y, k, size=12, fill="muted", font=MONO, t=t))
        body.append(text(632, y, v, size=12.5, font=MONO, t=t))
    return card(W, 160, t, "".join(body))


def languages(t: Theme, langs: Langs) -> str:
    opacities = [1, 0.78, 0.6, 0.45, 0.32, 0.22]
    x0, y0, bw = 24, 56, W - 48
    cw = bw / 3
    body, x = [], x0
    body.append(
        f'<clipPath id="bar"><rect x="{x0}" y="{y0}" width="{bw}" height="10" rx="5"/></clipPath>'
        '<g clip-path="url(#bar)">'
    )
    for i, (name, pct) in enumerate(langs):
        w = bw * pct / 100
        fill = t["muted"] if name == "Autres" else t["accent"]
        op = 0.35 if name == "Autres" else opacities[i]
        body.append(f'<rect x="{x:.2f}" y="{y0}" width="{w + 0.5:.2f}" height="10" fill="{fill}" fill-opacity="{op}"/>')
        x += w
    body.append("</g>")
    for i, (name, pct) in enumerate(langs):
        col, row = i % 3, i // 3
        lx, ly = x0 + col * cw, 100 + row * 32
        fill = t["muted"] if name == "Autres" else t["accent"]
        op = 0.35 if name == "Autres" else opacities[i]
        body.append(f'<rect x="{lx}" y="{ly - 9}" width="10" height="10" rx="2" fill="{fill}" fill-opacity="{op}"/>')
        body.append(text(lx + 18, ly, name, size=13, t=t))
        body.append(text(lx + cw - 32, ly, f"{pct:.1f} %", size=12, fill="muted", font=MONO, anchor="end", t=t))
    body.append(
        text(
            x0,
            178,
            "calcul hebdomadaire · GitHub + GitLab · octets de code par langage",
            size=11,
            fill="muted",
            font=MONO,
            t=t,
        )
    )
    return card(W, 200, t, "".join(body), "langages · dépôts privés inclus")


def stack(t: Theme) -> str:
    body: list[str] = []
    bottom = 0
    for c, rows in enumerate(STACK):
        x0 = 24 + c * (W // 2)
        y = 64
        for label, items in rows:
            body.append(text(x0, y + 4, label, size=11, fill="muted", font=MONO, t=t))
            x = x0 + 88
            for it in items:
                w = text_width(it, 12) + 16
                if x + w > x0 + W // 2 - 36:
                    y += 28
                    x = x0 + 88
                body.append(
                    f'<rect x="{x}" y="{y - 12}" width="{w:.1f}" height="22" rx="6" '
                    f'fill="{t["surface"]}" stroke="{t["border"]}"/>'
                )
                body.append(text(x + w / 2, y + 3.5, it, size=12, anchor="middle", t=t))
                x += w + 6
            y += 32
        bottom = max(bottom, y)
    return card(W, bottom + 4, t, "".join(body), "compétences")


def projects(t: Theme) -> str:
    cols, gap, pad = 3, 12, 24
    tw = (W - 2 * pad - (cols - 1) * gap) / cols
    th = 104
    body = []
    for i, (name, tech, desc) in enumerate(PROJECTS):
        x = pad + (i % cols) * (tw + gap)
        y = 52 + (i // cols) * (th + gap)
        body.append(
            f'<rect x="{x:.1f}" y="{y}" width="{tw:.1f}" height="{th}" rx="8" '
            f'fill="{t["surface"]}" stroke="{t["border"]}"/>'
        )
        body.append(text(x + 16, y + 28, name, size=14.5, weight=650, t=t))
        body.append(text(x + 16, y + 47, tech, size=11, fill="accent", font=MONO, t=t))
        for j, line in enumerate(wrap(desc, 35)[:2]):
            body.append(text(x + 16, y + 72 + j * 18, line, size=12.5, fill="muted", t=t))
    h = 52 + 2 * th + gap + 24
    return card(W, h, t, "".join(body), "projets · dépôts privés")


def box(
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    sub: str,
    t: Theme,
    strong: bool = False,
    dashed: bool = False,
) -> str:
    stroke = t["accent"] if strong else t["border"]
    dash = ' stroke-dasharray="5 4"' if dashed else ""
    out = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{t["surface"]}" stroke="{stroke}"{dash}/>'
    if sub:
        out += text(x + w / 2, y + h / 2 - 3, title, size=13, weight=600, anchor="middle", t=t)
        out += text(x + w / 2, y + h / 2 + 14, sub, size=11, fill="muted", font=MONO, anchor="middle", t=t)
    else:
        out += text(x + w / 2, y + h / 2 + 4.5, title, size=12.5, anchor="middle", t=t)
    return out


def link(points: list[tuple[float, float]], t: Theme, dashed: bool = False) -> str:
    pts = " ".join(f"{x},{y}" for x, y in points)
    dash = ' stroke-dasharray="4 3"' if dashed else ""
    return (
        f'<polyline points="{pts}" fill="none" stroke="{t["accent"]}" stroke-width="1.5"{dash} marker-end="url(#a)"/>'
    )


def zone(x: float, y: float, w: float, h: float, label: str, t: Theme) -> str:
    rect = (
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="none" '
        f'stroke="{t["border"]}" stroke-dasharray="2 3"/>'
    )
    return rect + text(
        x + 14, y + 22, label, size=10.5, fill="muted", font=MONO, weight=600, t=t, extra=' letter-spacing="1"'
    )


# Hôtes du cluster : pve1 en service, pve2 et pve3 prévus.
PVE1 = ["OPNsense · pare-feu", "cloudflared · DMZ", "Traefik · Authentik", "apps · K8s", "monitoring · PBS"]
PLANNED = [
    ("pve2", ["réplication ZFS", "bascule HA"]),
    ("pve3", ["quorum à 3 votes", "Ceph · OPNsense CARP"]),
]


def homelab(t: Theme) -> str:
    body = [
        f'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        f'<path d="M0 0L10 5L0 10z" fill="{t["accent"]}"/></marker></defs>',
        zone(30, 60, 210, 316, "INTERNET", t),
        zone(262, 60, 548, 316, "MAISON · AUCUN PORT ENTRANT", t),
    ]
    # Internet
    lx, lw, lh = 46, 168, 48
    body += [
        box(lx, 96, lw, lh, "Visiteurs", "HTTPS", t),
        box(lx, 168, lw, lh, "Cloudflare", "DNS · TLS · tunnel", t, strong=True),
        box(lx, 240, lw, lh, "gitlab.com", "CI · registry", t),
        box(lx, 312, lw, lh, "Stockage S3", "hors site · prévu", t, dashed=True),
        link([(lx + lw / 2, 144), (lx + lw / 2, 165)], t),
    ]
    # Maison : cluster Proxmox VE
    body.append(text(278, 108, "cluster Proxmox VE · ZFS · SDN VXLAN", size=11, fill="muted", font=MONO, t=t))
    hw, hgap, hy, hh = 164, 12, 124, 236
    hx = [278 + i * (hw + hgap) for i in range(3)]
    body.append(
        f'<rect x="{hx[0]}" y="{hy}" width="{hw}" height="{hh}" rx="8" fill="{t["accent"]}" fill-opacity="0.06" '
        f'stroke="{t["accent"]}"/>'
    )
    body.append(text(hx[0] + 12, hy + 26, "pve1", size=14, weight=700, t=t))
    body.append(text(hx[0] + 12, hy + 44, "en service · Ryzen 7", size=11, fill="muted", font=MONO, t=t))
    rows = []
    for i, name in enumerate(PVE1):
        ry = hy + 64 + i * 32
        rows.append(ry + 11)
        body.append(box(hx[0] + 12, ry, hw - 24, 22, "", "", t))
        body.append(text(hx[0] + hw / 2, ry + 15, name, size=11.5, anchor="middle", t=t))
    for x, (name, lines) in zip(hx[1:], PLANNED, strict=True):
        body.append(
            f'<rect x="{x}" y="{hy}" width="{hw}" height="{hh}" rx="8" fill="{t["surface"]}" '
            f'stroke="{t["border"]}" stroke-dasharray="5 4"/>'
        )
        body.append(text(x + 12, hy + 26, name, size=14, weight=700, fill="muted", t=t))
        body.append(text(x + 12, hy + 44, "prévu", size=11, fill="accent", font=MONO, t=t))
        for j, line in enumerate(lines):
            body.append(text(x + hw / 2, hy + 124 + j * 22, line, size=11.5, fill="muted", anchor="middle", t=t))
    # Liaisons : tunnel sortant, images signées tirées, copie hors site.
    px = hx[0] + 12
    body += [
        link([(px, rows[1]), (240, rows[1]), (240, 192), (lx + lw + 3, 192)], t),
        link([(lx + lw, 264), (240, 264), (240, rows[3]), (px - 3, rows[3])], t),
        link([(px, rows[4]), (250, rows[4]), (250, 336), (lx + lw + 3, 336)], t, dashed=True),
    ]
    return card(W, 396, t, "".join(body), "homelab · carte")


# ---------- langages ----------


def get(url: str, headers: dict[str, str]) -> Any:
    if not url.startswith((f"{API}/", f"{GITLAB_API}/")):
        raise ValueError(f"URL inattendue : {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "profile-cards", **headers})  # noqa: S310 (https vérifié)
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 (URL fixe en https)
        return json.load(r)


def fetch_github(tokens: list[str]) -> Bytes:
    repos_langs: Bytes = {}
    seen: set[int] = set()
    for token in tokens:
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        page = 1
        while True:
            repos = get(f"{API}/user/repos?per_page=100&page={page}&affiliation=owner,organization_member", headers)
            for repo in repos:
                if repo["fork"] or repo["id"] in seen:
                    continue
                seen.add(repo["id"])
                repos_langs[repo["name"].lower()] = get(repo["languages_url"], headers)
            if len(repos) < 100:
                break
            page += 1
    return repos_langs


def fetch_gitlab(token: str) -> Bytes:
    # L'API GitLab donne des pourcentages : pondérés par la taille du dépôt
    # (historique inclus), c'est une approximation des octets de code.
    headers = {"PRIVATE-TOKEN": token}
    repos_langs: Bytes = {}
    page = 1
    while True:
        projects = get(f"{GITLAB_API}/projects?membership=true&statistics=true&per_page=100&page={page}", headers)
        for p in projects:
            size = (p.get("statistics") or {}).get("repository_size", 0)
            if "forked_from_project" in p or not size:
                continue
            pct = get(f"{GITLAB_API}/projects/{p['id']}/languages", headers)
            repos_langs[p["path"].lower()] = {lang: v * size / 100 for lang, v in pct.items()}
        if len(projects) < 100:
            break
        page += 1
    return repos_langs


def rank(repos_langs: Bytes) -> Langs:
    totals: dict[str, float] = {}
    for langs in repos_langs.values():
        for lang, n in langs.items():
            totals[lang] = totals.get(lang, 0) + n
    total = sum(totals.values())
    if not total:
        sys.exit("aucun octet de code trouvé : jeton sans accès aux dépôts ?")
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    top = [(k, round(v * 100 / total, 1)) for k, v in ranked[:5]]
    rest = round(100 - sum(p for _, p in top), 1)
    if rest > 0:
        top.append(("Autres", rest))
    return top


def main() -> None:
    tokens = [s.strip() for s in os.environ.get("STATS_TOKENS", "").splitlines() if s.strip()]
    ASSETS.mkdir(exist_ok=True)
    gitlab_token = os.environ.get("GITLAB_TOKEN", "").strip()
    if tokens or gitlab_token:
        # Même nom des deux côtés (miroir, dépôt archivé) : GitLab, source de vérité, l'emporte.
        langs = rank({**fetch_github(tokens), **(fetch_gitlab(gitlab_token) if gitlab_token else {})})
        LANG_CACHE.write_text(json.dumps(langs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        langs = [tuple(x) for x in json.loads(LANG_CACHE.read_text(encoding="utf-8"))]
    for name, t in THEMES.items():
        for card_name, svg in {
            "hero": hero(t),
            "languages": languages(t, langs),
            "stack": stack(t),
            "projects": projects(t),
            "homelab": homelab(t),
        }.items():
            (ASSETS / f"{card_name}-{name}.svg").write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
