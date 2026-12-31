import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createRequire } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const mobileRoot = path.resolve(__dirname, '..');

function resolveTscScript() {
  const candidates = [
    path.join(mobileRoot, 'node_modules', 'typescript', 'bin', 'tsc'),
    '/tmp/kavach-mobile-nm/node_modules/typescript/bin/tsc',
  ];
  for (const script of candidates) {
    if (fs.existsSync(script)) {
      return script;
    }
  }
  throw new Error('Could not find tsc script. Install mobile deps or link node_modules first.');
}

const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kavach-wave1-verify-'));
const require = createRequire(import.meta.url);

try {
  const tscScript = resolveTscScript();
  execFileSync(
    process.execPath,
    [
      tscScript,
      '--outDir',
      outDir,
      '--rootDir',
      mobileRoot,
      '--module',
      'commonjs',
      '--target',
      'ES2020',
      '--moduleResolution',
      'node',
      '--strict',
      '--esModuleInterop',
      '--skipLibCheck',
      path.join(mobileRoot, 'utils', 'status.ts'),
      path.join(mobileRoot, 'utils', 'format.ts'),
      path.join(mobileRoot, 'constants', 'i18n.ts'),
      path.join(mobileRoot, 'services', 'mockData.ts'),
    ],
    { stdio: 'pipe' }
  );

  const { computeStatusBadge, mapStatusBadgeToVariant } = require(
    path.join(outDir, 'utils', 'status.js')
  );
  const {
    formatINR,
    bboxToSvgRect,
    computeContainedRect,
    clampHitTarget,
  } = require(path.join(outDir, 'utils', 'format.js'));
  const { STRINGS } = require(path.join(outDir, 'constants', 'i18n.js'));
  const { MOCK_SCAN_REPORTS, deriveScanSummary } = require(
    path.join(outDir, 'services', 'mockData.js')
  );

  let passed = 0;
  const check = (name, fn) => {
    fn();
    passed += 1;
    console.log(`PASS: ${name}`);
  };

  // 1. Canonical status_badge parity matching backend/app/schemas.py
  check('status_badge canonical policy matrix', () => {
    assert.equal(computeStatusBadge([{ category: 'walk_away_trap' }]), 'critical');
    assert.equal(
      computeStatusBadge([{ category: 'walk_away_trap' }, { category: 'missing_clause' }]),
      'critical'
    );
    assert.equal(computeStatusBadge([{ category: 'missing_clause' }]), 'warning');
    assert.equal(computeStatusBadge([{ category: 'negotiate' }]), 'warning');
    assert.equal(computeStatusBadge([]), 'safe');

    assert.equal(mapStatusBadgeToVariant('critical'), 'error');
    assert.equal(mapStatusBadgeToVariant('warning'), 'warning');
    assert.equal(mapStatusBadgeToVariant('safe'), 'safe');
  });

  // 2. Mock fixtures match canonical status_badge & cost math reconciliation
  check('mock fixtures status_badge parity', () => {
    const byId = Object.fromEntries(MOCK_SCAN_REPORTS.map((r) => [r.id, deriveScanSummary(r)]));
    assert.equal(byId['scan-jayanagar-bakery'].status_badge, 'critical');
    assert.equal(byId['scan-sri-lakshmi'].status_badge, 'critical');
    assert.equal(byId['scan-indiranagar-tailoring'].status_badge, 'warning');
  });

  check('cost_breakdown arithmetic & no unspecified GST baked in', () => {
    for (const report of MOCK_SCAN_REPORTS) {
      const addOnSum = report.cost_breakdown.add_ons.reduce((sum, a) => sum + a.amount, 0);
      assert.equal(
        report.cost_breakdown.printed_monthly_cost + addOnSum,
        report.cost_breakdown.true_monthly_cost,
        `Cost mismatch for ${report.id}`
      );
    }

    const lease = MOCK_SCAN_REPORTS.find((r) => r.id === 'scan-jayanagar-bakery');
    assert.equal(lease.cost_breakdown.printed_monthly_cost, 25000);
    assert.equal(lease.cost_breakdown.true_monthly_cost, 31000);
    assert.deepEqual(
      lease.cost_breakdown.add_ons.map((a) => a.amount),
      [3500, 2500]
    );

    const quote = MOCK_SCAN_REPORTS.find((r) => r.id === 'scan-sri-lakshmi');
    assert.equal(quote.cost_breakdown.printed_monthly_cost, 42000);
    assert.equal(quote.cost_breakdown.true_monthly_cost, 42000);
    assert.equal(quote.cost_breakdown.add_ons.length, 0);
  });

  // 3. Nullable page_number / verbatim_quote & optional metadata flags
  check('nullable page_number/verbatim_quote and optional flags present', () => {
    const allFindings = MOCK_SCAN_REPORTS.flatMap((r) => r.findings);
    assert.ok(allFindings.some((f) => f.verbatim_quote === null));
    assert.ok(allFindings.some((f) => f.page_number === null));
    assert.ok(allFindings.some((f) => f.is_handwritten_override === true));
    assert.ok(allFindings.some((f) => f.needs_human_review === true));
  });

  // 4. Supplier quote labels avoid "/mo" and "Monthly" terminology
  check('supplier_quote EN/KN labels contain no monthly suffixes', () => {
    for (const lang of ['en', 'kn']) {
      const s = STRINGS[lang];
      for (const value of [s.quoteTotalSuffix, s.trueEffectiveQuoteCost, s.printedQuote, s.trueQuoteTotal]) {
        assert.ok(!/\/mo\b/i.test(value), `${lang} quote label has /mo: ${value}`);
        assert.ok(!/monthly/i.test(value), `${lang} quote label has Monthly: ${value}`);
        assert.ok(!value.includes('/ತಿಂ'), `${lang} quote label has /ತಿಂ: ${value}`);
        assert.ok(!value.includes('ಮಾಸಿಕ'), `${lang} quote label has ಮಾಸಿಕ: ${value}`);
      }
    }
  });

  // 5. i18n EN vs KN key parity
  check('EN/KN i18n key parity', () => {
    const enKeys = Object.keys(STRINGS.en).sort();
    const knKeys = Object.keys(STRINGS.kn).sort();
    assert.deepEqual(enKeys, knKeys);
  });

  // 6. Aspect-preserving containment & bbox hit-target clamping
  check('computeContainedRect preserves aspect ratio for portrait and landscape', () => {
    const portrait = computeContainedRect(329, 232, 0.75);
    assert.ok(Math.abs(portrait.width / portrait.height - 0.75) < 0.001);
    assert.ok(portrait.left >= 0 && portrait.left + portrait.width <= 329.01);
    assert.ok(portrait.top >= 0 && portrait.top + portrait.height <= 232.01);

    const landscape = computeContainedRect(329, 232, 1.8);
    assert.ok(Math.abs(landscape.width / landscape.height - 1.8) < 0.001);
    assert.ok(landscape.left >= 0 && landscape.left + landscape.width <= 329.01);
    assert.ok(landscape.top >= 0 && landscape.top + landscape.height <= 232.01);
  });

  check('clampHitTarget keeps edge bboxes strictly inside frame bounds', () => {
    const content = computeContainedRect(329, 232, 0.75);
    const edgeCases = [
      [0, 0, 20, 20],
      [960, 960, 1000, 1000],
      [0, 980, 100, 1000],
      [970, 0, 1000, 80],
    ];
    for (const bbox of edgeCases) {
      const hit = clampHitTarget(bbox, content, 329, 232, 48);
      assert.ok(hit.left >= 0, `left < 0: ${JSON.stringify(hit)}`);
      assert.ok(hit.top >= 0, `top < 0: ${JSON.stringify(hit)}`);
      assert.ok(hit.left + hit.width <= 329.001, `right overflow: ${JSON.stringify(hit)}`);
      assert.ok(hit.top + hit.height <= 232.001, `bottom overflow: ${JSON.stringify(hit)}`);
      assert.ok(hit.width >= 48 && hit.height >= 48);
    }

    const clampedRect = bboxToSvgRect([-20, -10, 1050, 1020]);
    assert.equal(clampedRect.x, 0);
    assert.equal(clampedRect.y, 0);
    assert.equal(clampedRect.width, 1000);
    assert.equal(clampedRect.height, 1000);
  });

  // 7. Indian currency formatting
  check('formatINR Indian comma grouping', () => {
    assert.equal(formatINR(0), '₹0');
    assert.equal(formatINR(950), '₹950');
    assert.equal(formatINR(31000), '₹31,000');
    assert.equal(formatINR(250000), '₹2,50,000');
    assert.equal(formatINR(1250000), '₹12,50,000');
  });

  // 8. Static check: ScanSummaryCard trusts status_badge; AnnotatedDocumentPreview avoids stretch/none
  check('component source invariants', () => {
    const summarySrc = fs.readFileSync(
      path.join(mobileRoot, 'components', 'ScanSummaryCard.tsx'),
      'utf8'
    );
    assert.ok(!summarySrc.includes('walk_away_count >= 2'));
    assert.ok(summarySrc.includes('mapStatusBadgeToVariant(summary.status_badge)'));

    const previewSrc = fs.readFileSync(
      path.join(mobileRoot, 'components', 'AnnotatedDocumentPreview.tsx'),
      'utf8'
    );
    assert.ok(!previewSrc.includes('resizeMode="stretch"'));
    assert.ok(!previewSrc.includes('preserveAspectRatio="none"'));
    assert.ok(previewSrc.includes('resizeMode="contain"'));

    const clauseSrc = fs.readFileSync(
      path.join(mobileRoot, 'app', 'clause', '[scanId]', '[findingId].tsx'),
      'utf8'
    );
    assert.ok(clauseSrc.includes('finding.verbatim_quote?.trim()'));
    assert.ok(clauseSrc.includes('finding.page_number !== null'));
    assert.ok(clauseSrc.includes('isDirty'));
  });

  console.log(`\nALL ${passed} WAVE 1 REGRESSION CHECKS PASSED.`);
} finally {
  fs.rmSync(outDir, { recursive: true, force: true });
}
