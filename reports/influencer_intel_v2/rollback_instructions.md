# Rollback Instructions — Influencer Intel v2 Integration

**Date:** 2026-12-29

## 1. Immediate Runtime Rollback (Zero Code Changes)
Because `INFLUENCER_INTEL_V2_ENABLED` defaults to **`false`**, rollback requires only disabling the environment flag and restarting the FastAPI backend:

```powershell
# PowerShell
$env:INFLUENCER_INTEL_V2_ENABLED = "false"
```

Or in `.env`:
```env
INFLUENCER_INTEL_V2_ENABLED=false
```

Then restart the backend server. `backend/services/ai_service.py` will immediately instantiate `PlannerAgent(use_v2_router=False)`, routing all predictions back through the unchanged v1 `InfluencerIntelAgent`.

### Verify Rollback
```powershell
python -c "import backend.config; print(backend.config.INFLUENCER_INTEL_V2_ENABLED)"
# Expected output: False
```
And verify any newly generated plan reports:
- `agent_insights.influencer_intel.v2_router_enabled == false`
- `selected_creators[*].model_used == "influencer_intel_v1"`

## 2. Full Code Revert (Optional)
No v1 files, datasets, frozen v2 artifacts, or frontend files were altered. If you want to remove the integration wiring completely:
1. Remove the `INFLUENCER_INTEL_V2_ENABLED` line in `backend/config.py`.
2. Restore `PlannerAgent()` instantiation and remove `v2_router_enabled` / `route_counts` in `backend/services/ai_service.py`.
3. Remove `target_duration_seconds` passthrough and `route_counts` in `scripts/orchestrator/planner_tools.py`.
4. Revert `use_v2_router` and `intel_meta` additions in `scripts/planner/planner_agent.py`.
5. Optionally remove `scripts/influencer_intel_cold_start/v2_router_adapter.py` and `test_v2_integration.py` (leave `models/influencer_intel_v2/` and `reports/influencer_intel_v2/` intact for audit history).
