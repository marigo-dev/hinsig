# Changelog

## 2026-06-29 - Revenue Intelligence MVP Update

### Added

- Added future-date pricing analysis inside AI Insights with date selection, data checks, on-demand scraping, competitor comparison, and clear empty states.
- Added hotel quality scores and quality-adjusted competitor benchmarks so stronger brands do not distort the recommended price.
- Added four report variants: Executive Summary, Occupancy & ADR, Market Position, and AI Action Plan.
- Added direct PDF and Excel downloads with printable report previews.
- Added permanent hotel deletion to the admin catalog, including confirmation, own-property protection, and catalog exclusion records.
- Added automated tests for pricing guardrails, quality pricing, report file generation, authentication boundaries, role permissions, and tenant isolation.

### Changed

- Recalibrated the pricing engine around occupancy, booking window, pickup, current rate, configured floor, sold-out competitors, and quality-adjusted market data.
- Added stronger low-occupancy protection for near-stay dates so high competitor prices cannot create unsafe increases.
- Limited AI output to a narrow range around the verified pricing result while keeping the recommendation explanation AI-led.
- Improved AI conversations with date-aware hotel and market answers.
- Redesigned AI Insights, future pricing, report previews, admin hotel mappings, and responsive mobile layouts.
- Removed live LLM latency from report exports; reports now use cached or deterministic pricing advice.

### Fixed

- Fixed sold-out hotels incorrectly contributing fallback prices.
- Fixed future-date recommendations using the wrong date context.
- Fixed duplicate Ankara hotel records and preserved their Trivago mappings and historical relationships.
- Fixed PDF and Excel buttons failing to trigger browser downloads.
- Fixed report previews not changing with the selected report type.
- Fixed invalid JSON responses and mixed Turkish/English recommendation copy.

### Security

- Bound legacy API routes to the authenticated tenant context instead of trusting query-string tenant IDs.
- Rejected invalid bearer tokens instead of falling back to an admin context.
- Added role checks to settings, scraping, occupancy uploads, hotel administration, and setup mutations.
- Scoped scrape-job reads to the authenticated tenant.
- Kept the development-only demo bypass configurable through `ALLOW_DEMO_AUTH_BYPASS`; it must be disabled in production.

### Verification

- Backend test suite: 16 tests and 13 subtests passing.
- Frontend production build passing.
- PDF and XLSX signatures verified in automated tests.
- PDF and Excel downloads verified through the browser and the external demo tunnel.
