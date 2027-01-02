import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const mobileRoot = path.resolve(__dirname, '..');

let passed = 0;
async function check(name, fn) {
  await fn();
  console.log(`PASS: ${name}`);
  passed += 1;
}

const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kavach-phase1j-'));
try {
  const sources = [
    path.join(mobileRoot, 'services', 'api.ts'),
    path.join(mobileRoot, 'services', 'mockData.ts'),
  ];
  const program = ts.createProgram(sources, {
    target: ts.ScriptTarget.ES2022,
    module: ts.ModuleKind.CommonJS,
    moduleResolution: ts.ModuleResolutionKind.Node10,
    esModuleInterop: true,
    strict: true,
    skipLibCheck: true,
    outDir,
    rootDir: mobileRoot,
  });
  const diag = ts.getPreEmitDiagnostics(program);
  assert.equal(diag.length, 0, diag.map((d) => ts.flattenDiagnosticMessageText(d.messageText, '\n')).join('\n'));
  const emitResult = program.emit();
  assert.equal(emitResult.emitSkipped, false, 'TypeScript emit skipped');

  const apiMod = require(path.join(outDir, 'services', 'api.js'));
  const { validateApiBaseUrl, resolveMediaUrl, normalizeReportMediaUrls, createApiClient, ApiError } = apiMod;
  const TEST_TOKEN = 'A'.repeat(43);

  await check('valid HTTPS URL passes in release and dev builds', () => {
    const rel = validateApiBaseUrl('https://kavach-api.onrender.com', { isDev: false });
    assert.deepEqual(rel, { ok: true, baseUrl: 'https://kavach-api.onrender.com' });
    const dev = validateApiBaseUrl('https://kavach-api.onrender.com', { isDev: true });
    assert.deepEqual(dev, { ok: true, baseUrl: 'https://kavach-api.onrender.com' });
  });

  await check('trailing slashes and whitespace are normalized cleanly', () => {
    const rel = validateApiBaseUrl('  https://kavach-api.onrender.com///  ', { isDev: false });
    assert.equal(rel.ok, true);
    assert.equal(rel.baseUrl, 'https://kavach-api.onrender.com');
  });

  await check('query strings and hash fragments are rejected without echoing URL', async () => {
    const badUrls = [
      'https://kavach-api.onrender.com?token=secret123',
      'https://kavach-api.onrender.com#frag',
      'https://kavach-api.onrender.com/?a=1#b',
      'https://kavach-api.onrender.com?',
      'https://kavach-api.onrender.com#',
    ];
    for (const url of badUrls) {
      const res = validateApiBaseUrl(url, { isDev: false });
      assert.equal(res.ok, false, `Expected reject for ${url}`);
      assert.match(res.reason, /query|fragment/i);
      assert.ok(!res.reason.includes('secret123'), 'Error must not echo query value');
      assert.ok(!res.reason.includes(url), 'Error must not echo URL');

      const client = createApiClient({
        baseUrl: url,
        useMock: false,
        isDev: false,
        authToken: TEST_TOKEN,
      });
      await assert.rejects(
        () => client.listScans(),
        (err) => err instanceof ApiError && err.code === 'CONFIG_ERROR' && err.retryable === false
      );
    }
  });

  await check('example domains and subdomains are rejected while notexample.com is allowed', () => {
    const blocked = [
      'https://example.com',
      'https://sub.example.com',
      'https://a.b.example.org',
      'https://api.example.net',
      'https://example.org',
      'https://example.net',
    ];
    for (const url of blocked) {
      const res = validateApiBaseUrl(url, { isDev: false });
      assert.equal(res.ok, false, `Expected placeholder reject for ${url}`);
      assert.match(res.reason, /placeholder/i);
    }
    for (const allowed of ['https://notexample.com', 'https://my-example-app.com']) {
      const res = validateApiBaseUrl(allowed, { isDev: false });
      assert.equal(res.ok, true, `Expected allowed domain ${allowed}`);
    }
  });

  await check('globalThis.__DEV__ fallback enforces release HTTPS when isDev omitted', () => {
    const prev = globalThis.__DEV__;
    try {
      delete globalThis.__DEV__;
      assert.equal(validateApiBaseUrl('http://10.0.2.2:8000').ok, false);
      globalThis.__DEV__ = false;
      assert.equal(validateApiBaseUrl('http://10.0.2.2:8000').ok, false);
      globalThis.__DEV__ = true;
      assert.equal(validateApiBaseUrl('http://10.0.2.2:8000').ok, true);
    } finally {
      if (prev === undefined) delete globalThis.__DEV__;
      else globalThis.__DEV__ = prev;
    }
  });

  await check('resolveMediaUrl and normalizeReportMediaUrls block remote HTTP in release', () => {
    const httpsUrl = 'https://cdn.kavach.in/signed.wav?token=xyz';
    const fileUrl = 'file:///data/user/0/com.kavach.app/cache/photo.jpg';
    const httpUrl = 'http://insecure.kavach.in/audio.wav';

    assert.equal(resolveMediaUrl(httpsUrl, 'https://kavach-api.onrender.com', { isDev: false }), httpsUrl);
    assert.equal(resolveMediaUrl(fileUrl, 'https://kavach-api.onrender.com', { isDev: false }), fileUrl);
    assert.equal(resolveMediaUrl(httpUrl, 'https://kavach-api.onrender.com', { isDev: false }), null);
    assert.equal(resolveMediaUrl(httpUrl, 'http://10.0.2.2:8000', { isDev: true }), httpUrl);
    assert.equal(
      resolveMediaUrl('/api/media/scan-images/d1/s1/p1.jpg?sig=abc', 'https://kavach-api.onrender.com', { isDev: false }),
      'https://kavach-api.onrender.com/api/media/scan-images/d1/s1/p1.jpg?sig=abc'
    );

    const normalizedRel = normalizeReportMediaUrls(
      {
        id: 'scan-1',
        device_id: 'dev-1',
        doc_type: 'shop_lease',
        business_profile: 'udyam_micro',
        language: 'en',
        title: 'Test',
        created_at: '2027-01-01T00:00:00Z',
        status_badge: 'safe',
        image_urls: [httpUrl, httpsUrl, fileUrl],
        audio_summary_text_en: 'en',
        audio_summary_text_kn: 'kn',
        audio_summary_url: httpUrl,
        cost_breakdown: {
          printed_monthly_cost: 10000,
          true_monthly_cost: 10000,
          add_ons: [],
        },
        findings: [
          {
            id: 'f1',
            category: 'negotiate',
            title_en: 'T',
            title_kn: 'T',
            summary_en: 'S',
            summary_kn: 'S',
            explanation_en: 'E',
            explanation_kn: 'E',
            page_number: 1,
            bbox: null,
            verbatim_quote: null,
            audio_url: httpUrl,
            needs_review: false,
            counter_offer_en: 'C',
            counter_offer_kn: 'C',
          },
        ],
        needs_review: false,
      },
      'https://kavach-api.onrender.com',
      { isDev: false }
    );
    assert.deepEqual(normalizedRel.image_urls, [httpsUrl, fileUrl]);
    assert.equal(normalizedRel.audio_summary_url, null);
    assert.equal(normalizedRel.findings[0].audio_url, null);
  });

  await check('EAS build-time release guard reuses production validators and fails closed', () => {
    const pkg = JSON.parse(fs.readFileSync(path.join(mobileRoot, 'package.json'), 'utf8'));
    assert.equal(pkg.scripts['eas-build-post-install'], 'node scripts/check-eas-release-env.mjs');

    const guardPath = path.join(mobileRoot, 'scripts', 'check-eas-release-env.mjs');
    const runGuard = (envOverrides, args = []) =>
      spawnSync(process.execPath, [guardPath, ...args], {
        cwd: mobileRoot,
        encoding: 'utf8',
        env: {
          PATH: process.env.PATH,
          SystemRoot: process.env.SystemRoot,
          TEMP: process.env.TEMP,
          TMP: process.env.TMP,
          ...envOverrides,
        },
      });

    // Fail cases on preview / production / unknown EAS profile / --strict
    const failCases = [
      { EAS_BUILD_PROFILE: 'preview', EXPO_PUBLIC_API_URL: 'https://REPLACE-WITH-RENDER-BACKEND.invalid', EXPO_PUBLIC_USE_MOCK: 'false' },
      { EAS_BUILD_PROFILE: 'production', EXPO_PUBLIC_API_URL: 'http://10.0.2.2:8000', EXPO_PUBLIC_USE_MOCK: 'false' },
      { EAS_BUILD_PROFILE: 'preview', EXPO_PUBLIC_API_URL: '', EXPO_PUBLIC_USE_MOCK: 'false' },
      { EAS_BUILD_PROFILE: 'preview', EXPO_PUBLIC_API_URL: 'https://kavach-api.onrender.com?k=secretval', EXPO_PUBLIC_USE_MOCK: 'false' },
      { EAS_BUILD_PROFILE: 'preview', EXPO_PUBLIC_API_URL: 'https://sub.example.com', EXPO_PUBLIC_USE_MOCK: 'false' },
      { EAS_BUILD_PROFILE: 'preview', EXPO_PUBLIC_API_URL: 'https://kavach-api.onrender.com', EXPO_PUBLIC_USE_MOCK: 'true' },
      { EAS_BUILD: 'true', EXPO_PUBLIC_API_URL: 'https://REPLACE-WITH-RENDER-BACKEND.invalid', EXPO_PUBLIC_USE_MOCK: 'false' },
    ];
    for (const env of failCases) {
      const res = runGuard(env);
      assert.notEqual(res.status, 0, `Expected non-zero exit for ${JSON.stringify(env)}`);
      const combined = `${res.stdout}\n${res.stderr}`;
      if (env.EXPO_PUBLIC_API_URL) {
        assert.ok(!combined.includes(env.EXPO_PUBLIC_API_URL), 'Guard must not print EXPO_PUBLIC_API_URL');
      }
      assert.ok(!combined.includes('secretval'), 'Guard must not print query secret');
    }

    const strictFail = runGuard({ EXPO_PUBLIC_API_URL: 'http://localhost:8000', EXPO_PUBLIC_USE_MOCK: 'false' }, ['--strict']);
    assert.notEqual(strictFail.status, 0);

    // Pass cases
    const previewOk = runGuard({
      EAS_BUILD_PROFILE: 'preview',
      EXPO_PUBLIC_API_URL: 'https://kavach-api.onrender.com',
      EXPO_PUBLIC_USE_MOCK: 'false',
    });
    assert.equal(previewOk.status, 0, previewOk.stderr);
    assert.ok(!`${previewOk.stdout}${previewOk.stderr}`.includes('kavach-api.onrender.com'));

    const prodOk = runGuard({
      EAS_BUILD_PROFILE: 'production',
      EXPO_PUBLIC_API_URL: 'https://kavach-api.onrender.com',
      EXPO_PUBLIC_USE_MOCK: 'false',
    });
    assert.equal(prodOk.status, 0, prodOk.stderr);

    const devNoUrl = runGuard({ EAS_BUILD_PROFILE: 'development', EXPO_PUBLIC_USE_MOCK: 'false' });
    assert.equal(devNoUrl.status, 0, devNoUrl.stderr);

    const devHttp = runGuard({
      EAS_BUILD_PROFILE: 'development',
      EXPO_PUBLIC_API_URL: 'http://10.0.2.2:8000',
      EXPO_PUBLIC_USE_MOCK: 'false',
    });
    assert.equal(devHttp.status, 0, devHttp.stderr);
  });

  await check('HTTP URLs are rejected in release builds with CONFIG_ERROR', async () => {
    for (const url of ['http://10.0.2.2:8000', 'http://localhost:8000', 'http://api.kavach.in']) {
      const res = validateApiBaseUrl(url, { isDev: false });
      assert.equal(res.ok, false, `Expected reject for ${url}`);
      assert.match(res.reason, /HTTPS/i);
      assert.ok(!res.reason.includes(url), 'Error must not echo raw URL');

      const client = createApiClient({
        baseUrl: url,
        useMock: false,
        isDev: false,
        authToken: TEST_TOKEN,
      });
      await assert.rejects(
        () => client.listScans(),
        (err) => err instanceof ApiError && err.code === 'CONFIG_ERROR' && err.retryable === false
      );
    }
  });

  await check('local emulator HTTP URLs remain allowed in development builds', () => {
    const emu = validateApiBaseUrl('http://10.0.2.2:8000/', { isDev: true });
    assert.deepEqual(emu, { ok: true, baseUrl: 'http://10.0.2.2:8000' });
    const local = validateApiBaseUrl('http://localhost:8000', { isDev: true });
    assert.deepEqual(local, { ok: true, baseUrl: 'http://localhost:8000' });
  });

  await check('missing and blank URLs are rejected in release and dev builds', () => {
    for (const url of ['', '   ', null, undefined]) {
      assert.equal(validateApiBaseUrl(url, { isDev: false }).ok, false);
      assert.equal(validateApiBaseUrl(url, { isDev: true }).ok, false);
    }
  });

  await check('placeholder URLs are rejected without echoing value', async () => {
    const placeholders = [
      'https://REPLACE-WITH-RENDER-BACKEND.invalid',
      'https://your-service.onrender.com',
      'https://your-backend.onrender.com',
      'https://<service>.onrender.com',
      'https://placeholder.onrender.com',
      'https://api.example',
      'https://example.com',
    ];
    for (const url of placeholders) {
      const res = validateApiBaseUrl(url, { isDev: false });
      assert.equal(res.ok, false, `Expected placeholder reject for ${url}`);
      assert.match(res.reason, /placeholder/i);
      assert.ok(!res.reason.includes(url), 'Error must not echo placeholder URL');
      assert.equal(validateApiBaseUrl(url, { isDev: true }).ok, false);

      const client = createApiClient({
        baseUrl: url,
        useMock: false,
        isDev: false,
        authToken: TEST_TOKEN,
      });
      await assert.rejects(
        () => client.listScans(),
        (err) => err instanceof ApiError && err.code === 'CONFIG_ERROR' && err.retryable === false
      );
    }
  });

  await check('embedded credentials in URL are rejected without echoing secret', () => {
    const secret = 'SuperSecretPass123';
    const res = validateApiBaseUrl(`https://user:${secret}@kavach-api.onrender.com`, { isDev: false });
    assert.equal(res.ok, false);
    assert.ok(!res.reason.includes(secret), 'Error must not echo credential');
  });

  await check('EXPO_PUBLIC_USE_MOCK behavior preserved even with blank or placeholder URL', async () => {
    const clientBlank = createApiClient({ baseUrl: '', useMock: true, isDev: false });
    const listBlank = await clientBlank.listScans();
    assert.ok(Array.isArray(listBlank));
    const clientPh = createApiClient({
      baseUrl: 'https://REPLACE-WITH-RENDER-BACKEND.invalid',
      useMock: true,
      isDev: false,
    });
    const listPh = await clientPh.listScans();
    assert.ok(Array.isArray(listPh));
  });

  await check('eas.json defines valid development, preview APK, and production profiles', () => {
    const eas = JSON.parse(fs.readFileSync(path.join(mobileRoot, 'eas.json'), 'utf8'));
    assert.equal(eas.build.development.developmentClient, true);
    assert.equal(eas.build.development.env.EXPO_PUBLIC_USE_MOCK, 'false');
    assert.equal(eas.build.development.env.EXPO_PUBLIC_API_URL, undefined);

    for (const [profileName, expectedBuildType] of [
      ['preview', 'apk'],
      ['production', 'app-bundle'],
    ]) {
      const profile = eas.build[profileName];
      assert.equal(profile.android.buildType, expectedBuildType);
      assert.equal(profile.env.EXPO_PUBLIC_USE_MOCK, 'false');
      const apiUrl = profile.env.EXPO_PUBLIC_API_URL;
      const validated = validateApiBaseUrl(apiUrl, { isDev: false });
      assert.equal(validated.ok, true, `${profileName} URL rejected: ${validated.reason}`);
      assert.ok(!apiUrl.endsWith('/'), `${profileName} URL must not have trailing slash`);
      const parsed = new URL(apiUrl);
      assert.equal(parsed.protocol, 'https:');
      assert.equal(parsed.pathname, '/');
      assert.equal(parsed.search, '');
      assert.equal(parsed.hash, '');
    }
    assert.equal(eas.build.preview.distribution, 'internal');
  });

  await check('app.json and deviceId.ts preserve security, package, and audio settings', () => {
    const appJson = JSON.parse(fs.readFileSync(path.join(mobileRoot, 'app.json'), 'utf8'));
    assert.equal(appJson.expo.android.package, 'com.kavach.app');
    assert.equal(appJson.expo.android.allowBackup, false);
    assert.ok(appJson.expo.android.permissions.includes('android.permission.CAMERA'));

    const plugins = new Map(
      appJson.expo.plugins.map((entry) => (Array.isArray(entry) ? [entry[0], entry[1]] : [entry, {}]))
    );
    assert.equal(plugins.get('expo-camera').recordAudioAndroid, false);
    assert.equal(plugins.get('expo-image-picker').microphonePermission, false);
    assert.equal(plugins.get('expo-audio').recordAudioAndroid, false);
    assert.equal(plugins.get('expo-audio').enableBackgroundPlayback, false);
    assert.equal(plugins.get('expo-secure-store').configureAndroidBackup, false);

    const deviceIdSrc = fs.readFileSync(path.join(mobileRoot, 'services', 'deviceId.ts'), 'utf8');
    assert.ok(deviceIdSrc.includes("export const DEVICE_CREDENTIALS_STORAGE_KEY = 'kavach_device_credentials_v2';"));
    assert.ok(deviceIdSrc.includes('SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY'));
  });

  await check('AnnotatedDocumentPreview shows imageUnavailable in live mode when imageUri missing', () => {
    const previewSrc = fs.readFileSync(
      path.join(mobileRoot, 'components', 'AnnotatedDocumentPreview.tsx'),
      'utf8'
    );
    const reportSrc = fs.readFileSync(
      path.join(mobileRoot, 'app', 'report', '[id].tsx'),
      'utf8'
    );
    assert.ok(previewSrc.includes('allowMockSheetFallback?: boolean;'));
    assert.ok(previewSrc.includes('allowMockSheetFallback = false'));
    assert.ok(
      previewSrc.includes('(imageUri && imageLoadFailed) || (!imageUri && !allowMockSheetFallback)')
    );
    assert.ok(previewSrc.includes('{s.imageUnavailable}'));
    assert.ok(previewSrc.includes('getMockDocumentSheet(docType, pageNumber)'));
    assert.ok(reportSrc.includes('allowMockSheetFallback={isMockMode}'));
  });

  await check('RENDER_DEPLOYMENT.md documents EAS env precedence and origin-only URL format', () => {
    const docSrc = fs.readFileSync(
      path.resolve(mobileRoot, '..', 'docs', 'RENDER_DEPLOYMENT.md'),
      'utf8'
    );
    assert.match(docSrc, /override.*EAS Dashboard/i);
    assert.match(docSrc, /insufficient/i);
    assert.match(docSrc, /no `\/api` suffix/i);
    assert.match(docSrc, /no trailing slash/i);
    assert.match(docSrc, /no query string or fragment/i);
  });

  console.log(`\nALL ${passed} PHASE 1J.5A RELEASE CONFIG CHECKS PASSED.`);
} finally {
  fs.rmSync(outDir, { recursive: true, force: true });
}
