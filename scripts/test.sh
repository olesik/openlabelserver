#!/usr/bin/env bash
# OpenLabelServer test entrypoint — run from repository root.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

# shellcheck source=scripts/gates.sh
. "${ROOT}/scripts/gates.sh"

skipped=()

echo "==> Validating Docker Compose configuration"
compose_status=0
scripts/validate-compose.sh || compose_status=$?
if [[ "${compose_status}" -eq "${GATE_SKIPPED}" ]]; then
  skipped+=("compose validation")
elif [[ "${compose_status}" -ne 0 ]]; then
  exit "${compose_status}"
fi

echo "==> Validating JSON Schemas against examples"
python3 scripts/validate_schemas.py

echo "==> Validating OpenAPI specification"
python3 scripts/validate_openapi.py

echo "==> Validating API examples against the OpenAPI contract"
python3 scripts/validate_examples.py

echo "==> Testing the example validator"
python3 -m pytest -q tests/test_validate_examples.py

echo "==> Testing the API application skeleton and its credential layer"
python3 -m pytest -q tests/test_api_app.py tests/test_api_auth.py

echo "==> Testing the OpenTelemetry request metrics"
python3 -m pytest -q tests/test_metrics.py

echo "==> Testing database migrations, maintenance and storage models"
python3 -m pytest -q tests/test_database_migrations.py tests/test_database_maintenance.py tests/test_storage_models.py

echo "==> Testing the RenderSpec parser, coordinate, layout, clipping, binding, composition and object renderers"
python3 -m pytest -q tests/test_renderer_renderspec.py tests/test_renderer_coordinates.py tests/test_renderer_layout.py tests/test_renderer_clip.py tests/test_renderer_binding.py tests/test_renderer_composition.py tests/test_renderer_objects.py

echo "==> Testing the font loader, the geometry layer and the PDF/PostScript output backends"
python3 -m pytest -q tests/test_renderer_fonts.py tests/test_renderer_geometry.py tests/test_renderer_output.py

echo "==> Testing the asset registry and raster headers"
python3 -m pytest -q tests/test_renderer_assets.py

echo "==> Testing the barcode encoders and their bars"
python3 -m pytest -q tests/test_renderer_barcode.py

echo "==> Testing the QR code encoder and its grid"
python3 -m pytest -q tests/test_renderer_qrcode.py

echo "==> Testing the PDF417 encoder and its rows"
python3 -m pytest -q tests/test_renderer_pdf417.py

echo "==> Running conformance cases (CN/RS/SS/CS)"
if [ -n "${CONFORMANCE_REPORT:-}" ]; then
  python3 tests/conformance/runner.py --json > "${CONFORMANCE_REPORT}"
else
  python3 tests/conformance/runner.py
fi

echo "==> Checking the published claim against the runner and the report"
python3 -m pytest -q tests/test_claim_docs.py
if [ -n "${CONFORMANCE_REPORT:-}" ]; then
  python3 scripts/check_claim.py --report "${CONFORMANCE_REPORT}"
else
  python3 scripts/check_claim.py
fi

echo "==> Checking that the conformance cases catch a broken renderer"
python3 tests/conformance/mutations.py
python3 -m pytest -q tests/test_conformance_mutations.py

echo "==> Checking the suite's audit of its own claim and its raster comparison"
python3 -m pytest -q tests/test_conformance_audit.py tests/test_conformance_rasters.py tests/test_compare_rasters.py

echo "==> Testing the CP-PIPE pipeline and physical-output cases"
python3 -m pytest -q tests/test_pipeline_cases.py

echo "==> Checking the conformance job summary renderer"
python3 scripts/conformance_summary.py --check

echo "==> Testing the skipped-gate contract of the check entrypoints"
python3 -m pytest -q tests/test_gate_contract.py

echo "==> Testing the server the frontend image runs"
python3 -m pytest -q tests/test_frontend_server.py

echo "==> Testing the build the Compose stack serves"
python3 -m pytest -q tests/test_compose_app_stack.py

echo "==> Checking the CUPS/IPP peer the printing tests discover from"
python3 -m pytest -q -rs tests/test_printing_peer.py

echo "==> Testing the IPP codec"
python3 -m pytest -q tests/test_printing_ipp.py

echo "==> Testing CUPS printer discovery, capabilities and job history against the peer"
python3 -m pytest -q -rs tests/test_printing_cups.py

echo "==> Testing printer discovery reconciliation and the printers resource"
python3 -m pytest -q -rs tests/test_printing_discovery.py tests/test_printers.py

echo "==> Testing the published PH registration fixture"
python3 -m pytest -q tests/test_printing_registration.py

echo "==> Testing the PH measurement procedure, record format and helper"
python3 -m pytest -q tests/test_ph_measurement_record.py tests/test_ph_helper.py

echo "==> Testing the performance benchmark thresholds, judging and report"
python3 -m pytest -q tests/test_performance_benchmarks.py

echo "==> Testing the release metadata, checksums and OpenAPI compatibility gate"
python3 -m pytest -q tests/test_release.py tests/test_openapi_compatibility.py

echo "==> Measuring the printed label geometry on the peer"
python3 -m pytest -q -rs tests/test_printing_geometry.py

echo
if [[ ${#skipped[@]} -gt 0 ]]; then
  echo "Test steps skipped because a tool is missing:" >&2
  for step in "${skipped[@]}"; do
    echo "  - ${step}" >&2
  done
  echo "Install the missing tools and run this again; those steps were not run." >&2
  exit 1
fi

echo "All tests passed."
