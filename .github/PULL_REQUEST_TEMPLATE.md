## Summary
- Briefly describe the change and link the relevant architecture section (`docs/architecture/architecture.md` or `superpowers/audit/adr_review.md`).

## Verification Checklist
- [ ] `yamllint` & `kubectl kustomize` (17 targets) pass locally / in CI
- [ ] `pytest tests/unit/ -q` passes
- [ ] Version updates (if any) are pinned in `infra/versions.yaml` (no `:latest` / floating tags)

## Security Checklist
- [ ] No plaintext secrets, `.env`, or `age` private keys included
- [ ] Workflow changes keep top-level `permissions: {}` and least-privilege job permissions
- [ ] Policy/RBAC/NetworkPolicy impact reviewed

## Rollback Plan
- Revert this PR commit (`git revert <sha>`) and re-run `python -m infra.cli deploy` (Server-Side Apply) if already deployed to Staging.
