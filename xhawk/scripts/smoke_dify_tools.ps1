# 自动 smoke 脚本
param(
    [string]$BaseUrl = "http://127.0.0.1:8010"
)

$ErrorActionPreference = "Stop"

function Invoke-JsonPost {
    param(
        [string]$Path,
        [hashtable]$Body
    )
    $json = $Body | ConvertTo-Json -Depth 10
    Invoke-RestMethod -Method Post -Uri "$BaseUrl$Path" -ContentType "application/json" -Body $json -TimeoutSec 10
}

Write-Host "Checking $BaseUrl/health"
$health = Invoke-RestMethod -Method Get -Uri "$BaseUrl/health" -TimeoutSec 5
if ($health.status -ne "ok") {
    throw "Health check failed."
}
Write-Host "health OK repository=$($health.repository)"

$l1 = Invoke-JsonPost "/api/v1/diagnosis/l1" @{ warehouse_scope = @() }
if (-not $l1.snapshot_id -or -not $l1.risk_events) { throw "L1 contract check failed." }
Write-Host "diagnose_l1 OK"

$l2 = Invoke-JsonPost "/api/v1/diagnosis/l2" @{ category_id = "CAT-FRUIT"; warehouse_scope = @() }
if ($l2.category.category_id -ne "CAT-FRUIT" -or -not $l2.drill_down_skus) { throw "L2 contract check failed." }
Write-Host "diagnose_l2 OK"

$l3 = Invoke-JsonPost "/api/v1/diagnosis/l3" @{
    category_id = "CAT-FRUIT"
    sku_ids = @()
    warehouse_scope = @()
    scan_mode = "focused"
}
if (-not $l3.risk_events -or -not $l3.action_recommendations) { throw "L3 contract check failed." }
Write-Host "diagnose_l3 OK"

$l4 = Invoke-JsonPost "/api/v1/diagnosis/l4" @{
    sku_ids = @("MAT-FR-005")
    warehouse_scope = @()
    risk_event_ids = @()
}
if ($null -eq $l4.transfer_plans -or -not $l4.next_steps) { throw "L4 contract check failed." }
Write-Host "diagnose_l4 OK"

$l5 = Invoke-JsonPost "/api/v1/diagnosis/l5" @{
    sku_ids = @("MAT-FR-005")
    warehouse_ids = @()
    action_ids = @()
}
if (-not $l5.corrections) { throw "L5 contract check failed." }
Write-Host "diagnose_l5 OK"

$simulation = Invoke-JsonPost "/api/v1/simulation/run" @{
    scenario_type = "combined"
    sku_ids = @("MAT-FR-005")
    warehouse_scope = @()
    assumptions = @{ horizon_days = 7; discount = 0.7 }
}
if ($simulation.comparison_table.Count -ne 3) { throw "Simulation contract check failed." }
Write-Host "run_simulation OK"

$actions = Invoke-JsonPost "/api/v1/actions/submit" @{
    action_ids = @("ACT-001", "ACT-002")
    actions = @()
    approver = "demo-user"
    note = "MVP smoke test"
}
if ($actions.submitted_count -ne 2) { throw "Action submit contract check failed." }
Write-Host "submit_actions OK"

Write-Host "All Dify tool smoke checks passed."
