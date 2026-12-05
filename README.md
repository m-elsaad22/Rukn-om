# Rukn Oman

Live site: https://rukn-eltatawer.com/om

## Quality audit

```bash
export WP_USER=...
export WP_APP_PASSWORD=...
python3 scripts/oman_posts_quality_audit.py
```

Report: `docs/oman-posts-quality-audit.md`

## Link cities and categories

```bash
export WP_USER=...
export WP_APP_PASSWORD=...
python3 scripts/link_oman_taxonomies.py
```

Phases: `docs/oman-fix-phases.md`
