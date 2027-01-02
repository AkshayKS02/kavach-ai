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

const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kavach-phase1i-verify-'));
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
      path.join(mobileRoot, 'services', 'api.ts'),
      path.join(mobileRoot, 'constants', 'i18n.ts'),
    ],
    { stdio: 'pipe' }
  );

  const { createApiClient, ApiError } = require(path.join(outDir, 'services', 'api.js'));
  const { STRINGS } = require(path.join(outDir, 'constants', 'i18n.js'));

  const run = async () => {
    let passed = 0;
    const check = async (name, fn) => {
      await fn();
      passed += 1;
      console.log(`PASS: ${name}`);
    };

    const validToken = 'tok_test_valid_bearer_value_1234567890abcdef';

    await check('deleteScan sends Bearer DELETE and handles 200/404/502/401', async () => {
      const seen = [];
      let nextStatus = 200;
      let nextBody = { deleted: true, scan_id: 'scan-123', deleted_blobs: 2 };
      const client = createApiClient({
        baseUrl: 'https://api.kavach.test',
        useMock: false,
        authToken: validToken,
        fetchImpl: async (url, init) => {
          seen.push({ url: String(url), method: init.method, auth: init.headers.Authorization });
          return new Response(JSON.stringify(nextBody), {
            status: nextStatus,
            headers: { 'Content-Type': 'application/json' },
          });
        },
      });

      const ok = await client.deleteScan('scan-123');
      assert.deepEqual(ok, { deleted: true, scanId: 'scan-123', deletedBlobs: 2 });
      assert.equal(seen[0].method, 'DELETE');
      assert.equal(seen[0].url, 'https://api.kavach.test/api/scans/scan-123');
      assert.equal(seen[0].auth, `Bearer ${validToken}`);

      for (const status of [404, 502, 401]) {
        nextStatus = status;
        nextBody = { detail: `err-${status}` };
        await assert.rejects(
          () => client.deleteScan('scan-123'),
          (err) => err instanceof ApiError && err.status === status
        );
      }
    });

    await check('deleteDevice sends purge_data query and parses 200/202 responses', async () => {
      const seen = [];
      let status = 200;
      let body = {
        status: 'revoked',
        device_revoked: true,
        deleted_scans: 3,
        failed_scans: 0,
      };
      const client = createApiClient({
        baseUrl: 'https://api.kavach.test',
        useMock: false,
        authToken: validToken,
        fetchImpl: async (url, init) => {
          seen.push({ url: String(url), method: init.method });
          return new Response(JSON.stringify(body), {
            status,
            headers: { 'Content-Type': 'application/json' },
          });
        },
      });

      const full = await client.deleteDevice({ purgeData: true });
      assert.equal(full.status, 'revoked');
      assert.equal(full.deviceRevoked, true);
      assert.equal(full.deletedScans, 3);
      assert.equal(seen[0].url, 'https://api.kavach.test/api/devices/me?purge_data=true');

      status = 202;
      body = {
        status: 'revoked_partial_cleanup',
        device_revoked: true,
        deleted_scans: 2,
        failed_scans: 1,
      };
      const partial = await client.deleteDevice({ purgeData: true });
      assert.equal(partial.status, 'revoked_partial_cleanup');
      assert.equal(partial.failedScans, 1);
    });

    await check('Phase 1I.3 EN/KN deletion copy parity & exact confirmation text', async () => {
      assert.deepEqual(Object.keys(STRINGS.en).sort(), Object.keys(STRINGS.kn).sort());
      assert.equal(
        STRINGS.en.deleteReportConfirmBody,
        'This permanently deletes this report, its document image and Kannada audio. This cannot be undone.'
      );
      const snakeRe = /\b[a-z]{3,}_[a-z]{2,}(?:_[a-z0-9]+)*\b/;
      for (const [k, v] of Object.entries(STRINGS.kn)) {
        const sample = typeof v === 'function' ? v(2, 1) : v;
        assert.ok(
          !snakeRe.test(String(sample)),
          `Kannada string '${k}' contains snake_case token: ${sample}`
        );
      }
    });

    await check('mobile deletion UI wiring invariants', async () => {
      const ctxSrc = fs.readFileSync(path.join(mobileRoot, 'context', 'AppContext.tsx'), 'utf8');
      assert.ok(ctxSrc.includes('deleteScan = useCallback'));
      assert.ok(ctxSrc.includes('deleteDeviceData = useCallback'));
      assert.ok(ctxSrc.includes('if (!res.deviceRevoked)'));
      assert.ok(ctxSrc.includes('clearRevokedDeviceSession'));
      assert.ok(!ctxSrc.includes('clearDeviceCredentials('));
      assert.ok(ctxSrc.includes('deletingDeviceRef.current'));
      assert.ok(ctxSrc.includes('} finally {'));

      const reportSrc = fs.readFileSync(path.join(mobileRoot, 'app', 'report', '[id].tsx'), 'utf8');
      assert.equal((reportSrc.match(/const handleDeletePress =/g) ?? []).length, 1);
      assert.ok(reportSrc.includes('deletedRef.current'));
      assert.ok(reportSrc.includes('deleteReportConfirmBody'));
      assert.ok(reportSrc.includes('deleteReportAction'));

      const profileSrc = fs.readFileSync(path.join(mobileRoot, 'components', 'ProfilePickerModal.tsx'), 'utf8');
      assert.ok(profileSrc.includes('deleteAllStep1Title'));
      assert.ok(profileSrc.includes('deleteAllStep2Title'));
      assert.ok(profileSrc.includes('deleteAllPartialTitle'));
      assert.ok(profileSrc.includes('revoked_partial_cleanup'));

      const homeSrc = fs.readFileSync(path.join(mobileRoot, 'app', '(tabs)', 'index.tsx'), 'utf8');
      assert.ok(homeSrc.includes('onDeleteAllData='));
    });

    console.log(`\nALL ${passed} PHASE 1I MOBILE CHECKS PASSED.`);
  };

  run()
    .catch((err) => {
      console.error(err);
      process.exitCode = 1;
    })
    .finally(() => {
      fs.rmSync(outDir, { recursive: true, force: true });
    });
} catch (err) {
  fs.rmSync(outDir, { recursive: true, force: true });
  throw err;
}