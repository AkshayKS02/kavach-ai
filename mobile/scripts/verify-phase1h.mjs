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
    if (fs.existsSync(script)) return script;
  }
  throw new Error('Could not find tsc script.');
}

const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kavach-phase1h-verify-'));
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
      path.join(mobileRoot, 'utils', 'mediaRefresh.ts'),
      path.join(mobileRoot, 'constants', 'i18n.ts'),
    ],
    { stdio: 'pipe' }
  );

  const {
    isRefreshableRemoteUrl,
    shouldAttemptMediaRefresh,
    resolveAudioResumePosition,
    createMediaRefreshGuard,
  } = require(path.join(outDir, 'utils', 'mediaRefresh.js'));
  const { STRINGS } = require(path.join(outDir, 'constants', 'i18n.js'));

  let passed = 0;
  const check = (name, fn) => {
    fn();
    passed += 1;
    console.log(`PASS: ${name}`);
  };

  check('isRefreshableRemoteUrl allows only http(s)', () => {
    assert.equal(isRefreshableRemoteUrl('https://supabase.example/signed?token=abc'), true);
    assert.equal(isRefreshableRemoteUrl('http://10.0.2.2:8000/api/media/a.jpg'), true);
    assert.equal(isRefreshableRemoteUrl('file:///data/user/0/page.jpg'), false);
    assert.equal(isRefreshableRemoteUrl('content://media/external/1'), false);
    assert.equal(isRefreshableRemoteUrl(null), false);
    assert.equal(isRefreshableRemoteUrl(''), false);
  });

  check('shouldAttemptMediaRefresh enforces auth, mock, inFlight, and loop guards', () => {
    const empty = new Set();
    assert.equal(
      shouldAttemptMediaRefresh({
        url: 'https://cdn.example/a.jpg?sig=1',
        attemptedUrls: empty,
        slotRefreshCount: 0,
        isMockMode: false,
        authExpired: false,
        inFlight: false,
      }),
      true
    );
    // Auth expired must NOT trigger media refresh.
    assert.equal(
      shouldAttemptMediaRefresh({
        url: 'https://cdn.example/a.jpg?sig=1',
        attemptedUrls: empty,
        slotRefreshCount: 0,
        isMockMode: false,
        authExpired: true,
        inFlight: false,
      }),
      false
    );
    // Mock mode never refreshes.
    assert.equal(
      shouldAttemptMediaRefresh({
        url: 'https://cdn.example/a.jpg?sig=1',
        attemptedUrls: empty,
        slotRefreshCount: 0,
        isMockMode: true,
        authExpired: false,
        inFlight: false,
      }),
      false
    );
    // Concurrent in-flight request suppressed.
    assert.equal(
      shouldAttemptMediaRefresh({
        url: 'https://cdn.example/a.jpg?sig=1',
        attemptedUrls: empty,
        slotRefreshCount: 0,
        isMockMode: false,
        authExpired: false,
        inFlight: true,
      }),
      false
    );
    // Same URL never retried.
    assert.equal(
      shouldAttemptMediaRefresh({
        url: 'https://cdn.example/a.jpg?sig=1',
        attemptedUrls: new Set(['https://cdn.example/a.jpg?sig=1']),
        slotRefreshCount: 0,
        isMockMode: false,
        authExpired: false,
        inFlight: false,
      }),
      false
    );
    // Slot exhausted after 1 refresh (even with a new URL).
    assert.equal(
      shouldAttemptMediaRefresh({
        url: 'https://cdn.example/a.jpg?sig=2',
        attemptedUrls: new Set(['https://cdn.example/a.jpg?sig=1']),
        slotRefreshCount: 1,
        isMockMode: false,
        authExpired: false,
        inFlight: false,
      }),
      false
    );
  });

  check('createMediaRefreshGuard isolates slots and resets cleanly', () => {
    const guard = createMediaRefreshGuard(1);
    const state = { isMockMode: false, authExpired: false, inFlight: false };
    assert.equal(guard.canRefresh('image:1', 'https://x.test/1?v=1', state), true);
    guard.markAttempt('image:1', 'https://x.test/1?v=1');
    assert.equal(guard.canRefresh('image:1', 'https://x.test/1?v=2', state), false);
    assert.equal(guard.hasExhaustedSlot('image:1'), true);
    assert.equal(guard.canRefresh('summary-audio', 'https://x.test/s.wav?v=1', state), true);
    guard.reset();
    assert.equal(guard.hasExhaustedSlot('image:1'), false);
    assert.equal(guard.canRefresh('image:1', 'https://x.test/1?v=1', state), true);
  });

  check('resolveAudioResumePosition clamps safely', () => {
    assert.equal(resolveAudioResumePosition(0.2, 42), 0);
    assert.equal(resolveAudioResumePosition(12.5, 42), 12.5);
    assert.equal(resolveAudioResumePosition(41.9, 42), 41.5);
    assert.equal(resolveAudioResumePosition(NaN, 42), 0);
    assert.equal(resolveAudioResumePosition(10, 0), 10);
  });

  check('Phase 1H EN/KN i18n keys match and avoid internal snake_case leaks', () => {
    assert.deepEqual(Object.keys(STRINGS.en).sort(), Object.keys(STRINGS.kn).sort());
    const snakeRe = /\b[a-z]{3,}_[a-z]{2,}(?:_[a-z0-9]+)*\b/;
    for (const [k, v] of Object.entries(STRINGS.kn)) {
      const sample = typeof v === 'function' ? v(2, 3) : v;
      assert.ok(
        !snakeRe.test(String(sample)),
        `Kannada string '${k}' contains snake_case token: ${sample}`
      );
    }
  });

  check('source invariants for M-1, M-2, and M-5 UI wiring', () => {
    const costSrc = fs.readFileSync(path.join(mobileRoot, 'components', 'CostComparisonCard.tsx'), 'utf8');
    assert.ok(costSrc.includes('costDepositAssumptionNote'));
    assert.ok(costSrc.includes('costActualCashOutflow'));
    assert.ok(costSrc.includes('trueBoxSafe'));
    assert.equal(STRINGS.en.perMonthShort, '/mo');
    assert.equal(STRINGS.kn.perMonthShort, '/ತಿಂ');
    const perMonthMatches = costSrc.match(/s\.perMonthShort/g) ?? [];
    assert.equal(perMonthMatches.length, 2, 'CostComparisonCard should append /mo to both monthly disclosure lines');

    const findingCardSrc = fs.readFileSync(path.join(mobileRoot, 'components', 'FindingCard.tsx'), 'utf8');
    assert.match(findingCardSrc, /leftBadges:\s*\{[^}]*flexWrap:\s*'wrap'/s);
    assert.match(findingCardSrc, /topRow:\s*\{[^}]*alignItems:\s*'flex-start'/s);

    const previewSrc = fs.readFileSync(path.join(mobileRoot, 'components', 'AnnotatedDocumentPreview.tsx'), 'utf8');
    assert.ok(previewSrc.includes('onError'));
    assert.ok(previewSrc.includes('key={imageUri}'));

    const ctxSrc = fs.readFileSync(path.join(mobileRoot, 'context', 'AppContext.tsx'), 'utf8');
    assert.ok(ctxSrc.includes('inFlightForceReportsRef'));
    assert.ok(ctxSrc.includes('refreshReportMedia'));

    const reportSrc = fs.readFileSync(path.join(mobileRoot, 'app', 'report', '[id].tsx'), 'utf8');
    assert.ok(reportSrc.includes('FieldConfidenceCard'));
    assert.ok(reportSrc.includes('refreshReportMedia'));
    assert.ok(reportSrc.includes('AuthErrorCard'));

    const clauseSrc = fs.readFileSync(path.join(mobileRoot, 'app', 'clause', '[scanId]', '[findingId].tsx'), 'utf8');
    assert.ok(clauseSrc.includes('refreshReportMedia'));
    assert.ok(clauseSrc.includes('confidenceLowBadge'));

    const audioSrc = fs.readFileSync(path.join(mobileRoot, 'hooks', 'useKannadaAudio.ts'), 'utf8');
    assert.ok(audioSrc.includes('lastLoadedAudioUrlRef'));
    assert.ok(audioSrc.includes('resumeStateRef.current = null'));
  });

  console.log(`\nALL ${passed} PHASE 1H MOBILE CHECKS PASSED.`);
} finally {
  fs.rmSync(outDir, { recursive: true, force: true });
}
