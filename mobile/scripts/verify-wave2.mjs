import assert from 'node:assert/strict';
import fs from 'node:fs';
import Module, { createRequire } from 'node:module';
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

function resolveNodeModulesDir() {
  const localNm = path.join(mobileRoot, 'node_modules');
  if (fs.existsSync(localNm)) {
    return localNm;
  }
  const tmpNm = '/tmp/kavach-mobile-nm/node_modules';
  if (fs.existsSync(tmpNm)) {
    return tmpNm;
  }
  throw new Error('Could not find node_modules directory.');
}

function walkSourceFiles(dir) {
  const results = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules' || entry.name === '.expo' || entry.name === 'scripts') {
      continue;
    }
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walkSourceFiles(full));
    } else if (/\.(ts|tsx|js|jsx|mjs)$/.test(entry.name)) {
      results.push(full);
    }
  }
  return results;
}

const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kavach-wave2-verify-'));
const require = createRequire(import.meta.url);

async function main() {
  try {
    const tscScript = resolveTscScript();
    const nmDir = resolveNodeModulesDir();
    const tsconfigPath = path.join(outDir, 'tsconfig.verify.json');
    fs.writeFileSync(
      tsconfigPath,
      JSON.stringify(
        {
          compilerOptions: {
            outDir,
            rootDir: mobileRoot,
            module: 'commonjs',
            target: 'ES2020',
            moduleResolution: 'node',
            strict: true,
            esModuleInterop: true,
            skipLibCheck: true,
            baseUrl: mobileRoot,
            typeRoots: [path.join(nmDir, '@types')],
            paths: {
              '@/*': [path.join(mobileRoot, '*')],
              'react-native': [path.join(nmDir, 'react-native', 'types_generated', 'index.d.ts')],
              '*': [path.join(nmDir, '*')],
            },
          },
          files: [
            path.join(mobileRoot, 'services', 'api.ts'),
            path.join(mobileRoot, 'services', 'imagePrep.ts'),
            path.join(mobileRoot, 'services', 'deviceId.ts'),
            path.join(mobileRoot, 'services', 'mockData.ts'),
            path.join(mobileRoot, 'utils', 'status.ts'),
            path.join(mobileRoot, 'utils', 'format.ts'),
            path.join(mobileRoot, 'constants', 'theme.ts'),
            path.join(mobileRoot, 'constants', 'i18n.ts'),
            path.join(mobileRoot, 'hooks', 'useKannadaAudio.ts'),
          ],
        },
        null,
        2
      )
    );
    execFileSync(process.execPath, [tscScript, '--project', tsconfigPath], { stdio: 'pipe' });

    const originalLoad = Module._load;
    const events = [];
    let currentRemoteStatus = {
      isLoaded: false,
      playing: false,
      didJustFinish: false,
      duration: 42,
      currentTime: 0,
      error: null,
    };
    const hookState = [];
    const hookRefs = [];
    let hookEffects = [];
    let stateIdx = 0;
    let refIdx = 0;
    let speechCallbacks = null;
    const secureStoreMap = new Map();
    let secureStoreAvailable = true;
    let failNextSecureSet = false;
    let failNextSecureDelete = false;
    let snapshotDelayGetMs = 0;
    const secureStoreOptionCalls = [];
    const rnStubs = {
      'react-native': { Platform: { OS: 'ios' } },
      'expo-image-manipulator': {
        ImageManipulator: { manipulate: () => { throw new Error('stubbed in verify-wave2'); } },
        SaveFormat: { JPEG: 'jpeg' },
      },
      'expo-crypto': { randomUUID: () => '00000000-0000-4000-8000-000000000000' },
      'expo-secure-store': {
        AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY: 1,
        isAvailableAsync: async () => secureStoreAvailable,
        getItemAsync: async (key, options) => {
          secureStoreOptionCalls.push({ op: 'get', key, options });
          const snapshot = secureStoreMap.has(key) ? secureStoreMap.get(key) : null;
          if (snapshotDelayGetMs > 0) {
            await new Promise((r) => setTimeout(r, snapshotDelayGetMs));
          }
          return snapshot;
        },
        setItemAsync: async (key, value, options) => {
          secureStoreOptionCalls.push({ op: 'set', key, options });
          if (failNextSecureSet) {
            failNextSecureSet = false;
            throw new Error('SecureStore write failed');
          }
          secureStoreMap.set(key, value);
        },
        deleteItemAsync: async (key, options) => {
          secureStoreOptionCalls.push({ op: 'delete', key, options });
          if (failNextSecureDelete) {
            failNextSecureDelete = false;
            throw new Error('SecureStore delete failed');
          }
          secureStoreMap.delete(key);
        },
      },
      '@react-native-async-storage/async-storage': {
        default: { getItem: async () => null, setItem: async () => {} },
      },
      'expo-audio': {
        useAudioPlayer: () => ({
          play: () => {
            events.push('player.play');
            currentRemoteStatus = { ...currentRemoteStatus, playing: true };
          },
          pause: () => {
            events.push('player.pause');
            currentRemoteStatus = { ...currentRemoteStatus, playing: false };
          },
          seekTo: async () => {},
        }),
        useAudioPlayerStatus: () => currentRemoteStatus,
      },
      'expo-speech': {
        speak: (_text, opts) => {
          events.push('Speech.speak');
          speechCallbacks = opts ?? null;
        },
        stop: async () => {
          events.push('Speech.stop');
        },
      },
      react: {
        useState: (initial) => {
          const idx = stateIdx++;
          if (!(idx in hookState)) {
            hookState[idx] = typeof initial === 'function' ? initial() : initial;
          }
          const setter = (val) => {
            hookState[idx] = typeof val === 'function' ? val(hookState[idx]) : val;
          };
          return [hookState[idx], setter];
        },
        useRef: (initial) => {
          const idx = refIdx++;
          if (!(idx in hookRefs)) {
            hookRefs[idx] = { current: initial };
          }
          return hookRefs[idx];
        },
        useCallback: (fn) => fn,
        useEffect: (fn) => {
          hookEffects.push(fn);
        },
      },
    };
    Module._load = function patchedLoad(request, parent, isMain) {
      if (request.startsWith('@/')) {
        const mapped = path.join(outDir, `${request.slice(2)}.js`);
        return originalLoad.call(this, mapped, parent, isMain);
      }
      if (Object.prototype.hasOwnProperty.call(rnStubs, request)) {
        return rnStubs[request];
      }
      return originalLoad.call(this, request, parent, isMain);
    };

    let apiMod;
    let imagePrepMod;
    let deviceIdMod;
    let themeMod;
    let mockMod;
    let audioMod;
    try {
      apiMod = require(path.join(outDir, 'services', 'api.js'));
      imagePrepMod = require(path.join(outDir, 'services', 'imagePrep.js'));
      deviceIdMod = require(path.join(outDir, 'services', 'deviceId.js'));
      themeMod = require(path.join(outDir, 'constants', 'theme.js'));
      mockMod = require(path.join(outDir, 'services', 'mockData.js'));
      audioMod = require(path.join(outDir, 'hooks', 'useKannadaAudio.js'));

      // Execute audio hook regression while Module._load stubs are active.
      const renderAudioHook = () => {
        stateIdx = 0;
        refIdx = 0;
        hookEffects = [];
        const res = audioMod.useKannadaAudio({
          audioUrl: 'https://cdn.example.com/summary.wav',
          speechText: 'Kannada summary text',
          speechLanguage: 'kn-IN',
          estimatedDurationSeconds: 30,
        });
        for (const eff of hookEffects) {
          eff();
        }
        return res;
      };

      let audioHook = renderAudioHook();
      // 1) Initial slow buffering: tapping Play starts Speech.speak()
      audioHook.toggle();
      audioHook = renderAudioHook();
      assert.equal(events[events.length - 1], 'Speech.speak');
      assert.equal(audioHook.isPlaying, true);
      assert.equal(audioHook.source, 'speech');

      // 2) Remote audio subsequently finishes loading while speech is active
      currentRemoteStatus = { ...currentRemoteStatus, isLoaded: true, playing: false };
      audioHook = renderAudioHook();
      events.length = 0;

      // 3) Tapping Play MUST call Speech.stop() BEFORE player.play()
      audioHook.toggle();
      audioHook = renderAudioHook();
      assert.deepEqual(events.slice(0, 2), ['Speech.stop', 'player.play']);
      assert.equal(audioHook.source, 'audio');
      assert.equal(audioHook.isPlaying, true);

      // 4) Stale onDone callback from superseded Speech.speak must not break remote playback
      speechCallbacks?.onDone?.();
      audioHook = renderAudioHook();
      assert.equal(audioHook.isPlaying, true);
      assert.equal(audioHook.source, 'audio');

      // Clean up fallback timers before exiting check
      audioHook.stop();
    } finally {
      Module._load = originalLoad;
    }

    let passed = 0;
    const check = async (name, fn) => {
      await fn();
      passed += 1;
      console.log(`PASS: ${name}`);
    };

    // 1. deviceId validation matching backend/app/db.py:validate_device_id
    await check('deviceId validator matches backend constraints', () => {
      assert.equal(deviceIdMod.isValidDeviceId('550e8400-e29b-41d4-a716-446655440000'), true);
      assert.equal(deviceIdMod.isValidDeviceId('device_123.abc-9'), true);
      assert.equal(deviceIdMod.isValidDeviceId(''), false);
      assert.equal(deviceIdMod.isValidDeviceId('   '), false);
      assert.equal(deviceIdMod.isValidDeviceId('..'), false);
      assert.equal(deviceIdMod.isValidDeviceId('foo/../bar'), false);
      assert.equal(deviceIdMod.isValidDeviceId('dev id'), false);
      assert.equal(deviceIdMod.isValidDeviceId('a'.repeat(129)), false);
    });

    // 2. URL builder & relative media resolution (no duplicate ?device_id=)
    await check('URL builder and media URL resolution', () => {
      assert.equal(apiMod.normalizeBaseUrl('https://api.example.com/// '), 'https://api.example.com');
      assert.equal(
        apiMod.buildApiUrl('https://api.example.com/', '/api/scans', { device_id: 'dev 1' }),
        'https://api.example.com/api/scans?device_id=dev%201'
      );
      assert.equal(
        apiMod.buildApiUrl('https://api.example.com', '/api/scans/id%2F1', { device_id: 'abc' }),
        'https://api.example.com/api/scans/id%2F1?device_id=abc'
      );
      assert.equal(
        apiMod.resolveMediaUrl('/api/media/kannada-audio/d1/s1/sum.wav?device_id=d1', 'http://localhost:8000/'),
        'http://localhost:8000/api/media/kannada-audio/d1/s1/sum.wav?device_id=d1'
      );
      assert.equal(
        apiMod.resolveMediaUrl('https://cdn.example.com/signed.wav?token=xyz', 'http://localhost:8000'),
        'https://cdn.example.com/signed.wav?token=xyz'
      );
      assert.equal(apiMod.resolveMediaUrl(null, 'http://localhost:8000'), null);
    });

    // 3. parseUseMockEnv defaults to false
    await check('parseUseMockEnv defaults strictly to false', () => {
      assert.equal(apiMod.parseUseMockEnv(undefined), false);
      assert.equal(apiMod.parseUseMockEnv(''), false);
      assert.equal(apiMod.parseUseMockEnv('false'), false);
      assert.equal(apiMod.parseUseMockEnv('0'), false);
      assert.equal(apiMod.parseUseMockEnv('true'), true);
      assert.equal(apiMod.parseUseMockEnv('TRUE'), true);
      assert.equal(apiMod.parseUseMockEnv('1'), true);
    });

    const TEST_TOKEN = 'tok_test_0123456789abcdef0123456789abcdef';

    // 4. API client enforces CONFIG_ERROR when live mode has blank baseUrl
    await check('live mode with empty API URL throws CONFIG_ERROR (no silent mock)', async () => {
      const client = apiMod.createApiClient({ baseUrl: '', useMock: false, authToken: TEST_TOKEN });
      assert.equal(client.isConfigured, false);
      await assert.rejects(
        () => client.listScans(),
        (err) => err instanceof apiMod.ApiError && err.code === 'CONFIG_ERROR' && err.retryable === false
      );
    });

    // 5. GET /api/scans and GET /api/scans/{id} send Authorization: Bearer (no ?device_id=)
    await check('GET /api/scans and GET /api/scans/{id} attach Bearer auth without ?device_id= and resolve media URLs', async () => {
      const calls = [];
      const sampleReport = {
        ...mockMod.MOCK_SCAN_REPORTS[0],
        image_urls: ['/api/media/scan-images/dev-1/scan-1/page1.jpg?exp=999999&sig=abc'],
        audio_summary_url: '/api/media/kannada-audio/dev-1/scan-1/summary.wav?exp=999999&sig=def',
        findings: mockMod.MOCK_SCAN_REPORTS[0].findings.map((f, idx) => ({
          ...f,
          audio_url: idx === 0 ? '/api/media/kannada-audio/dev-1/scan-1/f1.wav?exp=999999&sig=ghi' : null,
        })),
      };
      const fakeFetch = async (url, init) => {
        calls.push({ url: String(url), method: init?.method, headers: init?.headers });
        if (String(url).endsWith('/api/scans')) {
          return {
            ok: true,
            status: 200,
            text: async () => JSON.stringify([mockMod.deriveScanSummary(sampleReport)]),
          };
        }
        return {
          ok: true,
          status: 200,
          text: async () => JSON.stringify(sampleReport),
        };
      };

      const client = apiMod.createApiClient({
        baseUrl: 'https://kavach.test',
        useMock: false,
        authToken: TEST_TOKEN,
        fetchImpl: fakeFetch,
      });

      const list = await client.listScans();
      assert.equal(list.length, 1);
      assert.equal(calls[0].url, 'https://kavach.test/api/scans');
      assert.equal(calls[0].method, 'GET');
      assert.equal(calls[0].headers?.Authorization, `Bearer ${TEST_TOKEN}`);
      assert.ok(!calls[0].url.includes(TEST_TOKEN));

      const report = await client.getScanReport('scan/1');
      assert.equal(calls[1].url, 'https://kavach.test/api/scans/scan%2F1');
      assert.equal(calls[1].method, 'GET');
      assert.equal(calls[1].headers?.Authorization, `Bearer ${TEST_TOKEN}`);
      assert.ok(!calls[1].url.includes('device_id='));
      assert.ok(!calls[1].url.includes(TEST_TOKEN));
      assert.equal(
        report.image_urls[0],
        'https://kavach.test/api/media/scan-images/dev-1/scan-1/page1.jpg?exp=999999&sig=abc'
      );
      assert.equal(
        report.audio_summary_url,
        'https://kavach.test/api/media/kannada-audio/dev-1/scan-1/summary.wav?exp=999999&sig=def'
      );
      assert.equal(
        report.findings[0].audio_url,
        'https://kavach.test/api/media/kannada-audio/dev-1/scan-1/f1.wav?exp=999999&sig=ghi'
      );
      assert.ok(!report.image_urls[0].includes(TEST_TOKEN));
    });

    // 6. POST /api/legibility and POST /api/scan multipart field contract (Expo SDK 58 bytes() part)
    await check('POST /api/legibility and POST /api/scan send required multipart fields without manual Content-Type', async () => {
      const captured = [];
      const sampleJpegBytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10]);
      const fakeFetch = async (url, init) => {
        const urlStr = String(url);
        if (urlStr.startsWith('file:///')) {
          if (urlStr.includes('empty')) {
            return { ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(0) };
          }
          if (urlStr.includes('missing')) {
            return { ok: false, status: 404, arrayBuffer: async () => new ArrayBuffer(0) };
          }
          return {
            ok: true,
            status: 200,
            arrayBuffer: async () => sampleJpegBytes.slice().buffer,
          };
        }
        captured.push({ url: urlStr, init });
        if (urlStr.endsWith('/api/legibility')) {
          return {
            ok: true,
            status: 200,
            text: async () => JSON.stringify(mockMod.MOCK_LEGIBILITY_BLURRY),
          };
        }
        return {
          ok: true,
          status: 200,
          text: async () => JSON.stringify(mockMod.MOCK_SCAN_REPORTS[0]),
        };
      };

      const client = apiMod.createApiClient({
        baseUrl: 'https://kavach.test',
        useMock: false,
        authToken: TEST_TOKEN,
        platformOS: 'native',
        fetchImpl: fakeFetch,
      });

      const leg = await client.checkLegibility(
        { uri: 'file:///p1.jpg', name: 'page-1.jpg', type: 'image/jpeg' },
        2
      );
      assert.equal(leg.is_legible, false);
      assert.equal(captured[0].url, 'https://kavach.test/api/legibility');
      assert.equal(captured[0].init.method, 'POST');
      assert.deepEqual(captured[0].init.headers, { Authorization: `Bearer ${TEST_TOKEN}` });
      assert.equal(captured[0].init.headers['Content-Type'], undefined);
      const legBody = captured[0].init.body;
      assert.equal(legBody.get('page_number'), '2');
      assert.ok(legBody.has('file'));
      const legFile = legBody.get('file');
      assert.equal(legFile.name, 'page-1.jpg');
      assert.equal(legFile.type, 'image/jpeg');
      const legBytes =
        typeof legFile.bytes === 'function'
          ? new Uint8Array(await legFile.bytes())
          : new Uint8Array(await legFile.arrayBuffer());
      assert.deepEqual(Array.from(legBytes), Array.from(sampleJpegBytes));

      await client.submitScan({
        files: [
          { uri: 'file:///p1.jpg', name: 'p1.jpg', type: 'image/jpeg' },
          { uri: 'file:///p2.jpg', name: 'p2.jpg', type: 'image/jpeg' },
        ],
        deviceId: 'dev-xyz',
        docType: 'supplier_quote',
        businessProfile: 'udyam_micro',
        language: 'kn',
      });
      assert.equal(captured[1].url, 'https://kavach.test/api/scan');
      assert.deepEqual(captured[1].init.headers, { Authorization: `Bearer ${TEST_TOKEN}` });
      assert.equal(captured[1].init.headers['Content-Type'], undefined);
      const scanBody = captured[1].init.body;
      assert.equal(scanBody.get('device_id'), 'dev-xyz');
      assert.equal(scanBody.get('doc_type'), 'supplier_quote');
      assert.equal(scanBody.get('business_profile'), 'udyam_micro');
      assert.equal(scanBody.get('language'), 'kn');
      const uploadedFiles = scanBody.getAll('files[]');
      assert.equal(uploadedFiles.length, 2);
      assert.equal(uploadedFiles[0].name, 'p1.jpg');
      assert.equal(uploadedFiles[1].name, 'p2.jpg');

      // Verify Expo SDK 58 FormData (_parts) receives { name, type, bytes() } part directly.
      const OrigFormData = globalThis.FormData;
      class MockExpoFormData {
        constructor() {
          this._parts = [];
        }
        append(name, value) {
          this._parts.push([String(name), value]);
        }
        get(name) {
          const hit = this._parts.find(([k]) => k === name);
          return hit ? hit[1] : null;
        }
        has(name) {
          return this._parts.some(([k]) => k === name);
        }
        getAll(name) {
          return this._parts.filter(([k]) => k === name).map(([, v]) => v);
        }
      }
      globalThis.FormData = MockExpoFormData;
      try {
        await client.checkLegibility(
          { uri: 'file:///expo.png', name: 'synthetic.png', type: 'image/png' },
          1
        );
        const expoBody = captured[2].init.body;
        assert.equal(expoBody.get('page_number'), '1');
        const expoPart = expoBody.get('file');
        assert.equal(expoPart.name, 'synthetic.png');
        assert.equal(expoPart.type, 'image/png');
        assert.equal(typeof expoPart.bytes, 'function');
        assert.deepEqual(Array.from(await expoPart.bytes()), Array.from(sampleJpegBytes));
      } finally {
        globalThis.FormData = OrigFormData;
      }

      // Empty file must fail fast locally and never be reported as NETWORK_ERROR or uploaded.
      await assert.rejects(
        () =>
          client.checkLegibility(
            { uri: 'file:///empty.jpg', name: 'empty.jpg', type: 'image/jpeg' },
            1
          ),
        (err) => err instanceof apiMod.ApiError && err.code === 'PARSE_ERROR'
      );

      // Missing/unreadable file URI must fail fast locally and not report NETWORK_ERROR.
      await assert.rejects(
        () =>
          client.checkLegibility(
            { uri: 'file:///missing.jpg', name: 'missing.jpg', type: 'image/jpeg' },
            1
          ),
        (err) => err instanceof apiMod.ApiError && err.code === 'PARSE_ERROR'
      );

      // Local FormData serialization errors must NOT be masked as NETWORK_ERROR.
      const serializationErrClient = apiMod.createApiClient({
        baseUrl: 'https://kavach.test',
        useMock: false,
        authToken: TEST_TOKEN,
        platformOS: 'native',
        fetchImpl: async (url) => {
          if (String(url).startsWith('file:///')) {
            return {
              ok: true,
              status: 200,
              arrayBuffer: async () => sampleJpegBytes.slice().buffer,
            };
          }
          throw new Error('Unsupported FormDataPart implementation');
        },
      });
      await assert.rejects(
        () =>
          serializationErrClient.checkLegibility(
            { uri: 'file:///p1.jpg', name: 'p1.jpg', type: 'image/jpeg' },
            1
          ),
        (err) =>
          err instanceof apiMod.ApiError &&
          err.code === 'PARSE_ERROR' &&
          err.cause instanceof Error &&
          err.cause.message.includes('Unsupported FormDataPart')
      );
      assert.equal(captured.length, 3);
    });

    // 7. Error handling: 404, 413, 422, timeout
    await check('API error parsing (404, 413, 422, 502) and timeout abort', async () => {
      const errorClient = (status, body) =>
        apiMod.createApiClient({
          baseUrl: 'https://kavach.test',
          useMock: false,
          authToken: TEST_TOKEN,
          fetchImpl: async () => ({
            ok: false,
            status,
            text: async () => body,
          }),
        });

      await assert.rejects(
        () => errorClient(404, JSON.stringify({ detail: 'Scan not found.' })).getScanReport('x'),
        (err) => err instanceof apiMod.ApiError && err.status === 404 && err.message === 'Scan not found.' && err.retryable === false
      );
      await assert.rejects(
        () =>
          errorClient(
            422,
            JSON.stringify({ detail: [{ loc: ['body', 'doc_type'], msg: 'Input should be shop_lease' }] })
          ).listScans(),
        (err) =>
          err instanceof apiMod.ApiError &&
          err.status === 422 &&
          err.message.includes('body.doc_type: Input should be shop_lease')
      );
      await assert.rejects(
        () => errorClient(413, '').listScans(),
        (err) => err instanceof apiMod.ApiError && err.status === 413 && /too large/i.test(err.message)
      );
      await assert.rejects(
        () => errorClient(502, '').listScans(),
        (err) => err instanceof apiMod.ApiError && err.status === 502 && err.retryable === true
      );

      const timeoutClient = apiMod.createApiClient({
        baseUrl: 'https://kavach.test',
        useMock: false,
        authToken: TEST_TOKEN,
        listTimeoutMs: 15,
        fetchImpl: (_url, init) =>
          new Promise((_resolve, reject) => {
            init.signal.addEventListener('abort', () => {
              const e = new Error('aborted');
              e.name = 'AbortError';
              reject(e);
            });
          }),
      });
      await assert.rejects(
        () => timeoutClient.listScans(),
        (err) => err instanceof apiMod.ApiError && err.code === 'TIMEOUT' && err.retryable === true
      );
    });

    // 8. Mock switch offline demo fallback
    await check('EXPO_PUBLIC_USE_MOCK=true offline demo fallback works without fetch', async () => {
      const client = apiMod.createApiClient({
        baseUrl: '',
        useMock: true,
        fetchImpl: async () => {
          throw new Error('fetch should not be called in mock mode');
        },
      });
      assert.equal(client.isMockMode, true);
      assert.equal(client.isConfigured, true);
      const list = await client.listScans('dev-local');
      assert.ok(list.length >= 3);
      const leg = await client.checkLegibility({ uri: 'file:///a.jpg', name: 'a.jpg', type: 'image/jpeg' }, 1);
      assert.equal(leg.is_legible, true);
      const created = await client.submitScan({
        files: [{ uri: 'file:///a.jpg', name: 'a.jpg', type: 'image/jpeg' }],
        deviceId: 'dev-local',
        docType: 'shop_lease',
        businessProfile: 'udyam_micro',
        language: 'en',
      });
      const fetched = await client.getScanReport(created.id, 'dev-local');
      assert.equal(fetched.id, created.id);
    });

    // 9. imagePrep constants & downscale-only bounds
    await check('imagePrep constants and downscale-only resize bounds', () => {
      assert.equal(imagePrepMod.MAX_UPLOAD_IMAGE_WIDTH, 1600);
      assert.equal(imagePrepMod.UPLOAD_JPEG_QUALITY, 0.85);
      assert.equal(imagePrepMod.MAX_UPLOAD_BYTES, 5 * 1024 * 1024);

      assert.equal(imagePrepMod.computeResizeAction(1200, 1600), null);
      assert.equal(imagePrepMod.computeResizeAction(1600, 2200), null);
      assert.deepEqual(imagePrepMod.computeResizeAction(3200, 2400), { width: 1600, height: 1200 });
      assert.deepEqual(imagePrepMod.computeResizeAction(4000, 3000), { width: 1600, height: 1200 });
      assert.equal(imagePrepMod.computeResizeAction(0, 100), null);
    });

    // 10. Font mapping & Kannada-safe line height invariants
    await check('theme fontFamilies and Kannada-safe line heights', () => {
      assert.equal(themeMod.fontFamilies.interMedium, 'Inter_500Medium');
      assert.equal(themeMod.fontFamilies.interSemiBold, 'Inter_600SemiBold');
      assert.equal(themeMod.fontFamilies.interBold, 'Inter_700Bold');
      assert.equal(themeMod.fontFamilies.kannadaRegular, 'NotoSansKannada_400Regular');
      assert.equal(themeMod.fontFamilies.kannadaMedium, 'NotoSansKannada_500Medium');
      assert.equal(themeMod.fontFamilies.kannadaSemiBold, 'NotoSansKannada_600SemiBold');

      const knBody = themeMod.getTypographyStyle('bodyMd', 'kn', true);
      assert.equal(knBody.fontFamily, 'NotoSansKannada_400Regular');
      assert.equal(knBody.fontWeight, undefined);
      assert.ok(knBody.lineHeight / knBody.fontSize >= 1.5);

      const enTitle = themeMod.getTypographyStyle('headlineMd', 'en', true);
      assert.equal(enTitle.fontFamily, 'Inter_700Bold');
      assert.equal(enTitle.fontWeight, undefined);

      const fallbackStyle = themeMod.getTypographyStyle('titleLg', 'kn', false);
      assert.equal(fallbackStyle.fontFamily, undefined);
      assert.equal(fallbackStyle.fontWeight, '600');
    });

    // 11. Package, env, lockfile, and static source audits
    await check('package.json SDK 58 / React 19.3.0 / no expo-av / no undefined dep', () => {
      const pkg = JSON.parse(fs.readFileSync(path.join(mobileRoot, 'package.json'), 'utf8'));
      assert.match(pkg.dependencies.expo, /^~58\./);
      assert.equal(pkg.dependencies.react, '19.3.0');
      assert.equal(pkg.dependencies['react-dom'], '19.3.0');
      assert.equal(pkg.dependencies['expo-av'], undefined);
      assert.equal(pkg.dependencies.undefined, undefined);
      for (const dep of [
        'expo-crypto',
        'expo-secure-store',
        '@react-native-async-storage/async-storage',
        'expo-font',
        '@expo-google-fonts/inter',
        '@expo-google-fonts/noto-sans-kannada',
      ]) {
        assert.ok(pkg.dependencies[dep], `Missing required dependency: ${dep}`);
      }
    });

    await check('.env.example and package-lock.json cleanliness', () => {
      const envExample = fs.readFileSync(path.join(mobileRoot, '.env.example'), 'utf8');
      assert.match(envExample, /^EXPO_PUBLIC_API_URL=\s*$/m);
      assert.match(envExample, /^EXPO_PUBLIC_USE_MOCK=false\s*$/m);

      const lockText = fs.readFileSync(path.join(mobileRoot, 'package-lock.json'), 'utf8');
      assert.ok(!lockText.includes('/tmp/'), 'package-lock.json must not reference /tmp/');
    });

    await check('static audit: zero web HTML tags, zero expo-av, zero hardcoded LAN IPs', () => {
      const files = walkSourceFiles(mobileRoot);
      const htmlTagRe = /<(div|span|button|img|input|textarea|select|p|h[1-6]|a)\b/;
      const lanIpRe = /\b(192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})\b/;

      for (const file of files) {
        const src = fs.readFileSync(file, 'utf8');
        const rel = path.relative(mobileRoot, file);
        assert.ok(!htmlTagRe.test(src), `Web HTML tag found in ${rel}`);
        assert.ok(!src.includes('expo-av'), `Deprecated expo-av found in ${rel}`);
        assert.ok(!lanIpRe.test(src), `Hardcoded LAN IP found in ${rel}`);
      }
    });

    await check('camera/audio/layout source invariants', () => {
      const cameraSrc = fs.readFileSync(path.join(mobileRoot, 'app', 'camera.tsx'), 'utf8');
      assert.ok(cameraSrc.includes('isMockMode ? buildInitialDemoPages() : []'));
      assert.ok(cameraSrc.includes('isMockMode && !showLiveCamera && activePage'));
      assert.ok(cameraSrc.includes('prepareImageForUpload'));
      assert.ok(cameraSrc.includes('apiClient.checkLegibility'));
      assert.ok(cameraSrc.includes('apiClient.submitScan'));

      const audioSrc = fs.readFileSync(path.join(mobileRoot, 'hooks', 'useKannadaAudio.ts'), 'utf8');
      assert.ok(audioSrc.includes('expo-audio'));
      assert.ok(audioSrc.includes('expo-speech'));
      assert.ok(audioSrc.includes('didFallbackFromUrl'));
      assert.ok(audioSrc.includes('status.error'));
      assert.ok(audioSrc.includes('resolveAudioTogglePlan'));
      assert.ok(audioSrc.includes('stopFallback'));

      const layoutSrc = fs.readFileSync(path.join(mobileRoot, 'app', '_layout.tsx'), 'utf8');
      assert.ok(layoutSrc.includes('useFonts'));
      assert.ok(layoutSrc.includes('FONT_LOAD_TIMEOUT_MS'));
      assert.ok(layoutSrc.includes('NotoSansKannada_400Regular'));
      assert.ok(layoutSrc.includes('Inter_700Bold'));
    });

    // 15. Audio toggle transition planning & buffering->remote race prevention
    await check('audio fallback stops Speech before remote player.play() starts', () => {
      assert.deepEqual(
        audioMod.resolveAudioTogglePlan({
          canPlayRemote: false,
          remotePlaying: false,
          fallbackPlaying: false,
          speechActive: false,
        }),
        { action: 'start_fallback' }
      );
      assert.deepEqual(
        audioMod.resolveAudioTogglePlan({
          canPlayRemote: false,
          remotePlaying: false,
          fallbackPlaying: true,
          speechActive: true,
        }),
        { action: 'stop_fallback' }
      );
      assert.deepEqual(
        audioMod.resolveAudioTogglePlan({
          canPlayRemote: true,
          remotePlaying: false,
          fallbackPlaying: true,
          speechActive: true,
        }),
        { action: 'play_remote', stopFallbackFirst: true }
      );
      assert.deepEqual(
        audioMod.resolveAudioTogglePlan({
          canPlayRemote: true,
          remotePlaying: true,
          fallbackPlaying: false,
          speechActive: false,
        }),
        { action: 'pause_remote', stopFallbackFirst: false }
      );
    });

    // 16. Expo Go Android double-encoded %2540 file:// URI single-decode retry + XHR fallback
    await check('multipart upload retries single-decoded %2540 file:// URI, preserves bytes, and handles XHR fallback/errors', async () => {
      const sampleBytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0x11, 0x22]);
      const seenFileUris = [];
      let capturedUploadPart = null;
      const fakeFetchDecode = async (url, init) => {
        const u = String(url);
        if (u.startsWith('file:///')) {
          seenFileUris.push(u);
          if (u.includes('%2540')) {
            return { ok: false, status: 404, arrayBuffer: async () => new ArrayBuffer(0) };
          }
          return {
            ok: true,
            status: 200,
            arrayBuffer: async () => sampleBytes.slice().buffer,
          };
        }
        const body = init?.body;
        if (body && typeof body.get === 'function') {
          capturedUploadPart = body.get('file');
        }
        return {
          ok: true,
          status: 200,
          text: async () => JSON.stringify(mockMod.MOCK_LEGIBILITY_CLEAR),
        };
      };

      const clientDecode = apiMod.createApiClient({
        baseUrl: 'https://kavach.test',
        useMock: false,
        authToken: TEST_TOKEN,
        fetchImpl: fakeFetchDecode,
      });
      await clientDecode.checkLegibility(
        {
          uri: 'file:///data/user/0/host.exp.exponent/cache/%2540owner%252Fkavach/page1.jpg',
          name: 'page1.jpg',
          type: 'image/jpeg',
        },
        1
      );
      assert.equal(seenFileUris.length, 2);
      assert.ok(seenFileUris[0].includes('%2540'));
      assert.ok(seenFileUris[1].includes('%40') && !seenFileUris[1].includes('%2540'));
      assert.ok(capturedUploadPart, 'Outgoing multipart FormData must include file part');
      const uploadedBytes =
        typeof capturedUploadPart.bytes === 'function'
          ? new Uint8Array(await capturedUploadPart.bytes())
          : new Uint8Array(await capturedUploadPart.arrayBuffer());
      assert.deepEqual(Array.from(uploadedBytes), Array.from(sampleBytes));

      // Verify XMLHttpRequest fallback on local file:// URI AND failure handling on non-0/non-200 status.
      const prevXhr = globalThis.XMLHttpRequest;
      let xhrOpenedUri = null;
      let mockXhrStatus = 0;
      let capturedXhrPart = null;
      class MockXhr {
        open(_method, uri) {
          xhrOpenedUri = uri;
        }
        send() {
          this.status = mockXhrStatus;
          this.response = sampleBytes.slice().buffer;
          this.onload?.();
        }
      }
      globalThis.XMLHttpRequest = MockXhr;
      try {
        const fakeFetchRejectFile = async (url, init) => {
          const u = String(url);
          if (u.startsWith('file:///')) {
            throw new TypeError('Network request failed for file URI');
          }
          if (init?.body && typeof init.body.get === 'function') {
            capturedXhrPart = init.body.get('file');
          }
          return {
            ok: true,
            status: 200,
            text: async () => JSON.stringify(mockMod.MOCK_LEGIBILITY_CLEAR),
          };
        };
        const clientXhr = apiMod.createApiClient({
          baseUrl: 'https://kavach.test',
          useMock: false,
          authToken: TEST_TOKEN,
          fetchImpl: fakeFetchRejectFile,
        });
        await clientXhr.checkLegibility(
          { uri: 'file:///cache/local-page.jpg', name: 'local-page.jpg', type: 'image/jpeg' },
          1
        );
        assert.equal(xhrOpenedUri, 'file:///cache/local-page.jpg');
        assert.ok(capturedXhrPart);
        const xhrUploadedBytes =
          typeof capturedXhrPart.bytes === 'function'
            ? new Uint8Array(await capturedXhrPart.bytes())
            : new Uint8Array(await capturedXhrPart.arrayBuffer());
        assert.deepEqual(Array.from(xhrUploadedBytes), Array.from(sampleBytes));

        // Non-0 / non-200 XHR status (e.g., 500) must reject with ApiError instead of uploading empty bytes.
        mockXhrStatus = 500;
        await assert.rejects(
          () =>
            clientXhr.checkLegibility(
              { uri: 'file:///cache/bad-page.jpg', name: 'bad-page.jpg', type: 'image/jpeg' },
              1
            ),
          (err) => err instanceof apiMod.ApiError && err.code === 'PARSE_ERROR'
        );
      } finally {
        globalThis.XMLHttpRequest = prevXhr;
      }
    });

    // 17. Beta safety guards: behavioral guard ordering, active JSX disclaimers, Android versionCode
    await check('beta safety guards enforced in camera handler, home/history JSX, and app.json', () => {
      const stripComments = (src) =>
        src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:])\/\/.*$/gm, '$1');

      const cameraSrc = stripComments(
        fs.readFileSync(path.join(mobileRoot, 'app', 'camera.tsx'), 'utf8')
      );
      const handleAnalyzeStart = cameraSrc.indexOf('const handleAnalyze = async () =>');
      assert.ok(handleAnalyzeStart >= 0, 'handleAnalyze handler must exist');
      const handleAnalyzeBody = cameraSrc.slice(handleAnalyzeStart, handleAnalyzeStart + 1600);
      const guardIdx = handleAnalyzeBody.indexOf('submittingRef.current)');
      const lockIdx = handleAnalyzeBody.indexOf('submittingRef.current = true');
      const firstAwaitIdx = handleAnalyzeBody.indexOf('await ');
      assert.ok(guardIdx >= 0 && lockIdx >= 0 && firstAwaitIdx >= 0);
      assert.ok(
        guardIdx < firstAwaitIdx && lockIdx < firstAwaitIdx,
        'submittingRef check and lock must run synchronously before first await'
      );
      assert.ok(handleAnalyzeBody.includes('submittingRef.current = false'));

      for (const relPath of [
        ['app', '(tabs)', 'index.tsx'],
        ['app', '(tabs)', 'history.tsx'],
      ]) {
        const screenSrc = stripComments(
          fs.readFileSync(path.join(mobileRoot, ...relPath), 'utf8')
        );
        const returnIdx = screenSrc.indexOf('return (');
        assert.ok(returnIdx >= 0, `${relPath.join('/')} must return JSX`);
        const jsxPortion = screenSrc.slice(returnIdx);
        assert.ok(
          jsxPortion.includes('{s.commercialFlagDisclaimer}'),
          `${relPath.join('/')} must render s.commercialFlagDisclaimer inside returned JSX`
        );
      }

      const appJson = JSON.parse(fs.readFileSync(path.join(mobileRoot, 'app.json'), 'utf8'));
      assert.equal(typeof appJson?.expo?.android?.versionCode, 'number');
      assert.ok(Number.isInteger(appJson.expo.android.versionCode));
      assert.ok(appJson.expo.android.versionCode >= 1);
    });

    // 18. Phase 1B SecureStore registration, persistence, concurrency, corruption, rotation, reconnect, no leakage
    await check('Phase 1B device auth lifecycle (SecureStore, register once, rotate, reconnect, no leakage)', async () => {
      deviceIdMod.resetDeviceIdCacheForTests();
      secureStoreMap.clear();
      secureStoreAvailable = true;
      failNextSecureSet = false;
      failNextSecureDelete = false;
      secureStoreOptionCalls.length = 0;

      let registerCalls = 0;
      let rotateCalls = 0;
      const firstToken = 'tok_first_0123456789abcdef0123456789abcdef';
      const rotatedToken = 'tok_rotat_fedcba9876543210fedcba9876543210';
      const thirdToken = 'tok_third_123456789abcdef0123456789abcde';
      const issuedId = '11111111-2222-4333-8444-555555555555';
      const newIssuedId = '99999999-8888-4777-8666-555555555555';
      const apiCalls = [];
      let rotateShouldFail = false;
      let registerShouldFail = false;
      let nextIssuedId = issuedId;
      let nextIssuedToken = firstToken;
      let nextRotateDeviceId = issuedId;
      let nextRotateToken = rotatedToken;
      const sampleJpegBytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 0x00, 0x10]);
      const origWarn = console.warn;
      const warnedLogs = [];
      console.warn = (...args) => warnedLogs.push(JSON.stringify(args));

      try {
        const authFetch = async (url, init) => {
          const u = String(url);
          if (u.startsWith('file:///')) {
            return {
              ok: true,
              status: 200,
              arrayBuffer: async () => sampleJpegBytes.slice().buffer,
            };
          }
          apiCalls.push({ url: u, method: init?.method, headers: init?.headers, body: init?.body });
          if (u.endsWith('/api/devices/register')) {
            registerCalls += 1;
            if (registerShouldFail) {
              throw new TypeError('network down');
            }
            await new Promise((r) => setTimeout(r, 15));
            return {
              ok: true,
              status: 201,
              text: async () =>
                JSON.stringify({
                  device_id: nextIssuedId,
                  device_token: nextIssuedToken,
                  token_type: 'Bearer',
                }),
            };
          }
          if (u.endsWith('/api/devices/rotate')) {
            rotateCalls += 1;
            if (rotateShouldFail) {
              return {
                ok: false,
                status: 500,
                text: async () => JSON.stringify({ detail: 'rotation failed' }),
              };
            }
            await new Promise((r) => setTimeout(r, 15));
            return {
              ok: true,
              status: 200,
              text: async () =>
                JSON.stringify({
                  device_id: nextRotateDeviceId,
                  device_token: nextRotateToken,
                  token_type: 'Bearer',
                }),
            };
          }
          if (u.endsWith('/api/scan')) {
            return {
              ok: true,
              status: 200,
              text: async () => JSON.stringify(mockMod.MOCK_SCAN_REPORTS[0]),
            };
          }
          return { ok: true, status: 200, text: async () => JSON.stringify([]) };
        };

        const client = apiMod.createApiClient({
          baseUrl: 'https://kavach.test',
          useMock: false,
          fetchImpl: authFetch,
        });

        // 18a. Uninitialized client fails closed instead of making unauthenticated calls.
        await assert.rejects(
          () => client.listScans(),
          (err) => err instanceof apiMod.ApiError && err.code === 'CONFIG_ERROR'
        );

        // 18b. SecureStore unavailable fails closed WITHOUT calling registerFn.
        secureStoreAvailable = false;
        registerCalls = 0;
        await assert.rejects(
          () => deviceIdMod.initializeDeviceSession(() => client.registerDevice()),
          /unavailable/i
        );
        assert.equal(registerCalls, 0);
        assert.equal(deviceIdMod.getCachedDeviceCredentials(), null);
        secureStoreAvailable = true;

        // 18c. api.registerDevice rejects malformed device_id values (L-3).
        for (const badId of ['../evil', '', '   ', 'dev id', 'a'.repeat(129)]) {
          nextIssuedId = badId;
          await assert.rejects(
            () => client.registerDevice(),
            (err) => err instanceof apiMod.ApiError && err.code === 'PARSE_ERROR'
          );
        }
        nextIssuedId = issuedId;

        // 18d. Registration network failure throws cleanly (no silent unauth session).
        registerShouldFail = true;
        await assert.rejects(() =>
          deviceIdMod.initializeDeviceSession(() => client.registerDevice())
        );
        assert.equal(secureStoreMap.size, 0);
        registerShouldFail = false;

        // 18e. Failed SecureStore setItemAsync during registration leaves cache and store empty.
        failNextSecureSet = true;
        await assert.rejects(
          () => deviceIdMod.initializeDeviceSession(() => client.registerDevice()),
          /write failed/i
        );
        assert.equal(deviceIdMod.getCachedDeviceCredentials(), null);
        assert.equal(secureStoreMap.size, 0);

        // 18f. Concurrent first-launch startup registers ONLY ONCE and persists in SecureStore.
        registerCalls = 0;
        const [s1, s2] = await Promise.all([
          deviceIdMod.initializeDeviceSession(() => client.registerDevice()),
          deviceIdMod.initializeDeviceSession(() => client.registerDevice()),
        ]);
        assert.equal(registerCalls, 1);
        assert.equal(s1.deviceId, issuedId);
        assert.equal(s1.deviceToken, firstToken);
        assert.deepEqual(s1, s2);
        assert.ok(secureStoreMap.has(deviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY));

        // 18g. Subsequent launch (memory cache cleared) reuses SecureStore credentials without re-registering.
        deviceIdMod.resetDeviceIdCacheForTests();
        const reloaded = await deviceIdMod.initializeDeviceSession(() => client.registerDevice());
        assert.equal(registerCalls, 1);
        assert.equal(reloaded.deviceToken, firstToken);

        // 18h. Corrupted/incomplete stored credentials are cleared and cleanly re-registered.
        deviceIdMod.resetDeviceIdCacheForTests();
        secureStoreMap.set(deviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY, '{"device_id":"only-id"}');
        const recovered = await deviceIdMod.initializeDeviceSession(() => client.registerDevice());
        assert.equal(registerCalls, 2);
        assert.equal(recovered.deviceToken, firstToken);

        // 18i. submitScan omits device_id from multipart FormData when deviceId is undefined.
        client.setAuthToken(firstToken);
        await client.submitScan({
          files: [{ uri: 'file:///p1.jpg', name: 'p1.jpg', type: 'image/jpeg' }],
          docType: 'shop_lease',
          businessProfile: 'udyam_micro',
          language: 'en',
        });
        const scanCall = apiCalls.find((c) => c.url.endsWith('/api/scan'));
        assert.ok(scanCall);
        assert.equal(scanCall.headers?.Authorization, `Bearer ${firstToken}`);
        assert.equal(scanCall.body.has('device_id'), false);

        // 18j. Failed rotation MUST leave existing valid token untouched in SecureStore and memory.
        rotateShouldFail = true;
        await assert.rejects(() =>
          deviceIdMod.rotateDeviceSession((tok) => client.rotateDeviceToken(tok))
        );
        assert.equal(deviceIdMod.getCachedDeviceCredentials().deviceToken, firstToken);
        rotateShouldFail = false;

        // 18k. Mismatched device_id in rotation response is rejected & preserves previous credentials.
        nextRotateDeviceId = '22222222-3333-4444-8555-666666666666';
        await assert.rejects(
          () => deviceIdMod.rotateDeviceSession((tok) => client.rotateDeviceToken(tok)),
          /did not match/i
        );
        assert.equal(deviceIdMod.getCachedDeviceCredentials().deviceToken, firstToken);
        assert.equal(
          deviceIdMod.parseStoredCredentials(
            secureStoreMap.get(deviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY)
          ).deviceToken,
          firstToken
        );
        nextRotateDeviceId = issuedId;

        // 18l. Failed SecureStore write during rotation preserves previous local credentials.
        failNextSecureSet = true;
        await assert.rejects(
          () => deviceIdMod.rotateDeviceSession((tok) => client.rotateDeviceToken(tok)),
          /write failed/i
        );
        assert.equal(deviceIdMod.getCachedDeviceCredentials().deviceToken, firstToken);
        assert.equal(
          deviceIdMod.parseStoredCredentials(
            secureStoreMap.get(deviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY)
          ).deviceToken,
          firstToken
        );

        // 18m. Concurrent rotateDeviceSession calls are single-flight (exactly 1 rotation request).
        rotateCalls = 0;
        const [rot1, rot2] = await Promise.all([
          deviceIdMod.rotateDeviceSession((tok) => client.rotateDeviceToken(tok)),
          deviceIdMod.rotateDeviceSession((tok) => client.rotateDeviceToken(tok)),
        ]);
        assert.equal(rotateCalls, 1);
        assert.equal(rot1.deviceId, issuedId);
        assert.equal(rot1.deviceToken, rotatedToken);
        assert.deepEqual(rot1, rot2);
        assert.equal(
          deviceIdMod.parseStoredCredentials(
            secureStoreMap.get(deviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY)
          ).deviceToken,
          rotatedToken
        );

        // 18n. Race guard (L-2): clearDeviceCredentials invalidates in-flight init & rotate.
        deviceIdMod.resetDeviceIdCacheForTests();
        secureStoreMap.clear();
        const raceInit = deviceIdMod.initializeDeviceSession(async () => {
          await new Promise((r) => setTimeout(r, 20));
          return { deviceId: issuedId, deviceToken: thirdToken };
        });
        await new Promise((r) => setTimeout(r, 5));
        await deviceIdMod.clearDeviceCredentials();
        await assert.rejects(() => raceInit, /cleared/i);
        assert.equal(deviceIdMod.getCachedDeviceCredentials(), null);
        assert.equal(secureStoreMap.size, 0);

        await deviceIdMod.persistDeviceCredentials({ deviceId: issuedId, deviceToken: firstToken });
        const raceRotate = deviceIdMod.rotateDeviceSession(async () => {
          await new Promise((r) => setTimeout(r, 20));
          return { deviceId: issuedId, deviceToken: thirdToken };
        });
        await new Promise((r) => setTimeout(r, 5));
        await deviceIdMod.clearDeviceCredentials();
        await assert.rejects(() => raceRotate, /cleared/i);
        assert.equal(deviceIdMod.getCachedDeviceCredentials(), null);
        assert.equal(secureStoreMap.size, 0);

        // 18o. reconnectDeviceSession failure paths & single-flight success.
        await deviceIdMod.persistDeviceCredentials({ deviceId: issuedId, deviceToken: firstToken });
        let clearedHookCalls = 0;

        // Strict delete failure aborts reconnect without calling registerFn.
        registerCalls = 0;
        failNextSecureDelete = true;
        await assert.rejects(
          () =>
            deviceIdMod.reconnectDeviceSession(() => client.registerDevice(), {
              onCredentialsCleared: () => {
                clearedHookCalls += 1;
              },
            }),
          /delete failed/i
        );
        assert.equal(registerCalls, 0);
        assert.equal(clearedHookCalls, 0);

        // SecureStore unavailable during reconnect fails closed without calling registerFn.
        secureStoreAvailable = false;
        await assert.rejects(
          () =>
            deviceIdMod.reconnectDeviceSession(() => client.registerDevice(), {
              onCredentialsCleared: () => {
                clearedHookCalls += 1;
              },
            }),
          /unavailable/i
        );
        assert.equal(registerCalls, 0);
        secureStoreAvailable = true;

        // Registration network failure after clear leaves store and cache empty.
        registerShouldFail = true;
        await assert.rejects(() =>
          deviceIdMod.reconnectDeviceSession(() => client.registerDevice(), {
            onCredentialsCleared: () => {
              clearedHookCalls += 1;
            },
          })
        );
        assert.equal(clearedHookCalls, 1);
        assert.equal(deviceIdMod.getCachedDeviceCredentials(), null);
        assert.equal(secureStoreMap.size, 0);
        registerShouldFail = false;

        // Concurrent reconnect calls run single-flight and persist the new identity.
        nextIssuedId = newIssuedId;
        nextIssuedToken = thirdToken;
        registerCalls = 0;
        clearedHookCalls = 0;
        const [rc1, rc2] = await Promise.all([
          deviceIdMod.reconnectDeviceSession(() => client.registerDevice(), {
            onCredentialsCleared: () => {
              clearedHookCalls += 1;
            },
          }),
          deviceIdMod.reconnectDeviceSession(() => client.registerDevice(), {
            onCredentialsCleared: () => {
              clearedHookCalls += 1;
            },
          }),
        ]);
        assert.equal(registerCalls, 1);
        assert.equal(clearedHookCalls, 1);
        assert.equal(rc1.deviceId, newIssuedId);
        assert.equal(rc1.deviceToken, thirdToken);
        assert.deepEqual(rc1, rc2);
        assert.equal(
          deviceIdMod.parseStoredCredentials(
            secureStoreMap.get(deviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY)
          ).deviceId,
          newIssuedId
        );

        // 18p. Every SecureStore get/set/delete call passes AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY.
        assert.ok(secureStoreOptionCalls.length > 0);
        for (const op of ['get', 'set', 'delete']) {
          assert.ok(
            secureStoreOptionCalls.some((c) => c.op === op),
            `Expected SecureStore ${op} call`
          );
        }
        for (const call of secureStoreOptionCalls) {
          assert.deepEqual(call.options, {
            keychainAccessible: 1,
          });
        }

        // 18q. R-1: Bridge snapshot-then-yield during loadDeviceCredentials cannot resurrect cleared creds
        // or delete a newer SecureStore entry after generation advances.
        deviceIdMod.resetDeviceIdCacheForTests();
        secureStoreMap.clear();
        await deviceIdMod.persistDeviceCredentials({ deviceId: issuedId, deviceToken: firstToken });
        deviceIdMod.resetDeviceIdCacheForTests();
        snapshotDelayGetMs = 30;
        const staleLoadInit = deviceIdMod.initializeDeviceSession(async () => ({
          deviceId: newIssuedId,
          deviceToken: thirdToken,
        }));
        await new Promise((r) => setTimeout(r, 5));
        await deviceIdMod.clearDeviceCredentials();
        await assert.rejects(() => staleLoadInit, /cleared/i);
        assert.equal(deviceIdMod.getCachedDeviceCredentials(), null);
        assert.equal(secureStoreMap.size, 0);
        snapshotDelayGetMs = 0;
        const afterClearInit = await deviceIdMod.initializeDeviceSession(async () => ({
          deviceId: newIssuedId,
          deviceToken: thirdToken,
        }));
        assert.equal(afterClearInit.deviceId, newIssuedId);
        assert.equal(afterClearInit.deviceToken, thirdToken);

        // Stale corrupt read must NOT delete a newer valid entry written after clear.
        deviceIdMod.resetDeviceIdCacheForTests();
        secureStoreMap.set(deviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY, '{"bad":true}');
        snapshotDelayGetMs = 30;
        const staleCorruptLoad = deviceIdMod.loadDeviceCredentials();
        await new Promise((r) => setTimeout(r, 5));
        await deviceIdMod.clearDeviceCredentials();
        snapshotDelayGetMs = 0;
        await deviceIdMod.persistDeviceCredentials({ deviceId: newIssuedId, deviceToken: thirdToken });
        assert.equal(await staleCorruptLoad, null);
        assert.equal(
          deviceIdMod.parseStoredCredentials(
            secureStoreMap.get(deviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY)
          ).deviceId,
          newIssuedId
        );

        // 18r. R-2: Concurrent initializeDeviceSession() joins active reconnectDeviceSession() (1 register call).
        deviceIdMod.resetDeviceIdCacheForTests();
        secureStoreMap.clear();
        await deviceIdMod.persistDeviceCredentials({ deviceId: issuedId, deviceToken: firstToken });
        registerCalls = 0;
        let resolveReconnectReg;
        const reconnectGate = new Promise((r) => {
          resolveReconnectReg = r;
        });
        const activeReconnect = deviceIdMod.reconnectDeviceSession(async () => {
          registerCalls += 1;
          await reconnectGate;
          return { deviceId: newIssuedId, deviceToken: thirdToken };
        });
        await new Promise((r) => setTimeout(r, 5));
        // Concurrent rotate during reconnect must be rejected (R-6 lower-level guard).
        await assert.rejects(
          () => deviceIdMod.rotateDeviceSession(async () => ({ deviceId: newIssuedId, deviceToken: rotatedToken })),
          /reconnect/i
        );
        const joinedInit = deviceIdMod.initializeDeviceSession(async () => {
          registerCalls += 1;
          return { deviceId: issuedId, deviceToken: rotatedToken };
        });
        resolveReconnectReg();
        const [recOut, initOut] = await Promise.all([activeReconnect, joinedInit]);
        assert.equal(registerCalls, 1);
        assert.equal(recOut.deviceId, newIssuedId);
        assert.equal(initOut.deviceId, newIssuedId);
        assert.deepEqual(recOut, initOut);

        // 18s. R-4: clearDeviceCredentials({ strict: true }) checks availability before clearing memory.
        secureStoreAvailable = false;
        await assert.rejects(
          () => deviceIdMod.clearDeviceCredentials({ strict: true }),
          /unavailable/i
        );
        assert.equal(deviceIdMod.getCachedDeviceCredentials().deviceId, newIssuedId);
        secureStoreAvailable = true;

        // 18t. No raw token leaked into URLs or __DEV__ logs.
        for (const call of apiCalls) {
          assert.ok(!call.url.includes(firstToken));
          assert.ok(!call.url.includes(rotatedToken));
          assert.ok(!call.url.includes(thirdToken));
        }
        const logsJoined = warnedLogs.join(' ');
        assert.ok(!logsJoined.includes(firstToken));
        assert.ok(!logsJoined.includes(rotatedToken));
        assert.ok(!logsJoined.includes(thirdToken));
      } finally {
        console.warn = origWarn;
        snapshotDelayGetMs = 0;
        deviceIdMod.resetDeviceIdCacheForTests();
        secureStoreMap.clear();
        secureStoreAvailable = true;
        failNextSecureSet = false;
        failNextSecureDelete = false;
      }
    });

    // 19. Phase 1B AppContext concurrency: identity epoch (R-3), expired retry (R-5), rotate/reconnect & rotate 401 (R-6)
    await check('AppContext deferred concurrency (identity epoch, expired retry, rotate vs reconnect, rotate 401)', async () => {
      const ctxTsconfig = path.join(outDir, 'tsconfig.appctx.json');
      fs.writeFileSync(
        ctxTsconfig,
        JSON.stringify(
          {
            compilerOptions: {
              outDir,
              rootDir: mobileRoot,
              module: 'commonjs',
              target: 'ES2020',
              jsx: 'react-jsx',
              moduleResolution: 'node',
              strict: false,
              esModuleInterop: true,
              skipLibCheck: true,
              baseUrl: mobileRoot,
              typeRoots: [path.join(nmDir, '@types')],
              paths: {
                '@/*': [path.join(mobileRoot, '*')],
                'react-native': [path.join(nmDir, 'react-native', 'types_generated', 'index.d.ts')],
                '*': [path.join(nmDir, '*')],
              },
            },
            files: [
              path.join(mobileRoot, 'context', 'AppContext.tsx'),
              path.join(mobileRoot, 'services', 'deviceId.ts'),
              path.join(mobileRoot, 'services', 'api.ts'),
              path.join(mobileRoot, 'services', 'mockData.ts'),
            ],
          },
          null,
          2
        )
      );
      execFileSync(process.execPath, [tscScript, '--project', ctxTsconfig], { stdio: 'pipe' });

      const ctxStates = [];
      const ctxRefs = [];
      let cStateIdx = 0;
      let cRefIdx = 0;
      let cEffects = [];

      const deferred = () => {
        let resolve;
        let reject;
        const promise = new Promise((res, rej) => {
          resolve = res;
          reject = rej;
        });
        return { promise, resolve, reject };
      };

      const oldId = '11111111-2222-4333-8444-555555555555';
      const newId = '99999999-8888-4777-8666-555555555555';
      const oldTok = 'tok_ctx_old_0123456789abcdef0123456789abc';
      const newTok = 'tok_ctx_new_0123456789abcdef0123456789abc';
      const oldSummary = mockMod.deriveScanSummary({
        ...mockMod.MOCK_SCAN_REPORTS[0],
        id: 'scan-old-identity',
        title: 'OLD IDENTITY SCAN',
      });
      const newSummary = mockMod.deriveScanSummary({
        ...mockMod.MOCK_SCAN_REPORTS[0],
        id: 'scan-new-identity',
        title: 'NEW IDENTITY SCAN',
      });
      const oldReport = {
        ...mockMod.MOCK_SCAN_REPORTS[0],
        id: 'scan-old-identity',
        title: 'OLD IDENTITY REPORT',
      };

      let listScansImpl = async () => [oldSummary];
      let getReportImpl = async () => oldReport;
      let registerImpl = async () => ({ deviceId: newId, deviceToken: newTok });
      let rotateImpl = async () => {
        throw new apiMod.ApiError('HTTP_ERROR', 'Invalid bearer token.', {
          status: 401,
          retryable: false,
        });
      };
      let currentTokenOnClient = null;
      const fakeApiClient = {
        isConfigured: true,
        setAuthToken: (tok) => {
          currentTokenOnClient = tok;
        },
        registerDevice: () => registerImpl(),
        rotateDeviceToken: (tok) => rotateImpl(tok),
        listScans: () => listScansImpl(),
        getScanReport: (id) => getReportImpl(id),
      };

      const prevLoad = Module._load;
      const ctxStore = new Map();
      let ctxModule;
      Module._load = function ctxPatch(request, parent, isMain) {
        if (request === 'react/jsx-runtime') {
          return {
            jsx: (_type, props) => props.value,
            jsxs: (_type, props) => props.value,
            Fragment: 'Fragment',
          };
        }
        if (request === 'react') {
          return {
            createContext: () => ({ Provider: 'Provider' }),
            useContext: () => null,
            useState: (init) => {
              const i = cStateIdx++;
              if (!(i in ctxStates)) {
                ctxStates[i] = typeof init === 'function' ? init() : init;
              }
              return [
                ctxStates[i],
                (val) => {
                  ctxStates[i] = typeof val === 'function' ? val(ctxStates[i]) : val;
                },
              ];
            },
            useRef: (init) => {
              const i = cRefIdx++;
              if (!(i in ctxRefs)) {
                ctxRefs[i] = { current: init };
              }
              return ctxRefs[i];
            },
            useCallback: (fn) => fn,
            useMemo: (fn) => fn(),
            useEffect: (fn) => {
              cEffects.push(fn);
            },
          };
        }
        if (request === 'expo-secure-store') {
          return {
            AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY: 1,
            isAvailableAsync: async () => true,
            getItemAsync: async (k) => (ctxStore.has(k) ? ctxStore.get(k) : null),
            setItemAsync: async (k, v) => {
              ctxStore.set(k, v);
            },
            deleteItemAsync: async (k) => {
              ctxStore.delete(k);
            },
          };
        }
        if (request === '@/services/api') {
          return {
            ApiError: apiMod.ApiError,
            EXPO_PUBLIC_API_URL: 'https://kavach.test',
            EXPO_PUBLIC_USE_MOCK: false,
            apiClient: fakeApiClient,
          };
        }
        if (request.startsWith('@/')) {
          return prevLoad.call(this, path.join(outDir, `${request.slice(2)}.js`), parent, isMain);
        }
        return prevLoad.call(this, request, parent, isMain);
      };

      try {
        // Clear require cache for compiled deviceId & AppContext so they pick up ctx stubs.
        const ctxDeviceIdPath = path.join(outDir, 'services', 'deviceId.js');
        const ctxAppPath = path.join(outDir, 'context', 'AppContext.js');
        delete require.cache[ctxDeviceIdPath];
        delete require.cache[ctxAppPath];
        const ctxDeviceIdMod = require(ctxDeviceIdPath);
        ctxModule = require(ctxAppPath);

        ctxDeviceIdMod.resetDeviceIdCacheForTests();
        ctxStore.clear();
        await ctxDeviceIdMod.persistDeviceCredentials({ deviceId: oldId, deviceToken: oldTok });

        const renderProvider = (runEffects = false) => {
          cStateIdx = 0;
          cRefIdx = 0;
          cEffects = [];
          const val = ctxModule.AppProvider({ children: null, fontsLoaded: true });
          if (runEffects) {
            for (const eff of cEffects) eff();
          }
          return val;
        };

        // Initial mount & effect settles onto oldId with oldTok.
        renderProvider(true);
        await new Promise((r) => setTimeout(r, 15));
        let ctx = renderProvider(true);
        await new Promise((r) => setTimeout(r, 15));
        ctx = renderProvider(false);
        assert.equal(ctx.deviceId, oldId);
        assert.equal(currentTokenOnClient, oldTok);

        // F) Rotate returning 401 marks session expired and does NOT delete stored credentials.
        const rotOk = await ctx.rotateDeviceCredentials();
        ctx = renderProvider(false);
        assert.equal(rotOk, false);
        assert.equal(ctx.deviceAuthExpired, true);
        assert.equal(ctxStore.has(ctxDeviceIdMod.DEVICE_CREDENTIALS_STORAGE_KEY), true);

        // D) retryDeviceAuth() while expired MUST NOT register or clear expired state.
        let regCalls = 0;
        registerImpl = async () => {
          regCalls += 1;
          return { deviceId: newId, deviceToken: newTok };
        };
        const expiredRetry = await ctx.retryDeviceAuth();
        ctx = renderProvider(false);
        assert.equal(expiredRetry.ok, false);
        assert.equal(regCalls, 0);
        assert.equal(ctx.deviceAuthExpired, true);

        // C + E) Start old refreshScans() & fetchReportById() (deferred), then reconnect.
        // While reconnect is in flight, concurrent rotateDeviceCredentials() MUST be rejected.
        const oldListDef = deferred();
        const oldReportDef = deferred();
        const reconnectRegDef = deferred();
        listScansImpl = () => oldListDef.promise;
        getReportImpl = () => oldReportDef.promise;
        registerImpl = () => {
          regCalls += 1;
          return reconnectRegDef.promise;
        };

        const staleListPromise = ctx.refreshScans({ isRefresh: false });
        const staleReportPromise = ctx.fetchReportById('scan-old-identity');
        ctx = renderProvider(false);

        const reconnectPromise = ctx.reconnectAsNewDevice();
        await new Promise((r) => setTimeout(r, 5));

        // E) Rotation during reconnect is rejected without making a rotation call.
        let rotateCalledDuringReconnect = false;
        rotateImpl = async () => {
          rotateCalledDuringReconnect = true;
          return { deviceId: newId, deviceToken: newTok };
        };
        const rotDuringReconnect = await ctx.rotateDeviceCredentials();
        assert.equal(rotDuringReconnect, false);
        assert.equal(rotateCalledDuringReconnect, false);

        // Finish reconnect under newId; new history list returns [newSummary].
        listScansImpl = async () => [newSummary];
        reconnectRegDef.resolve({ deviceId: newId, deviceToken: newTok });
        const recResult = await reconnectPromise;
        ctx = renderProvider(false);
        assert.equal(recResult.ok, true);
        assert.equal(ctx.deviceId, newId);
        assert.equal(currentTokenOnClient, newTok);
        assert.equal(ctx.deviceAuthExpired, false);
        assert.deepEqual(
          ctx.summaries.map((s) => s.id),
          ['scan-new-identity']
        );

        // Now resolve stale old-identity refreshScans & fetchReportById AFTER reconnect!
        // Neither may overwrite summaries, reportsById, deviceAuthExpired, or error state.
        oldListDef.resolve([oldSummary]);
        oldReportDef.resolve(oldReport);
        await Promise.all([staleListPromise, staleReportPromise]);
        ctx = renderProvider(false);
        assert.deepEqual(
          ctx.summaries.map((s) => s.id),
          ['scan-new-identity']
        );
        assert.equal(ctx.getScanById('scan-old-identity'), undefined);
        assert.equal(ctx.deviceAuthExpired, false);
        assert.equal(ctx.scansError, null);
        assert.equal(ctx.scansLoading, false);
      } finally {
        Module._load = prevLoad;
      }
    });

    // 20. Phase 1B remediation invariants (Android backup, confirmation UX, no auto-reconnect, L-1/L-4)
    await check('Phase 1B remediation invariants (allowBackup=false, explicit reconnect confirmation, camera auth result)', () => {
      const appJson = JSON.parse(fs.readFileSync(path.join(mobileRoot, 'app.json'), 'utf8'));
      assert.equal(appJson?.expo?.android?.allowBackup, false);
      assert.ok(
        Array.isArray(appJson?.expo?.plugins) &&
          appJson.expo.plugins.some(
            (entry) =>
              entry === 'expo-secure-store' ||
              (Array.isArray(entry) && entry[0] === 'expo-secure-store')
          )
      );

      const authCardSrc = fs.readFileSync(
        path.join(mobileRoot, 'components', 'AuthErrorCard.tsx'),
        'utf8'
      );
      assert.ok(authCardSrc.includes('Alert.alert(s.deviceAuthReconnectTitle, s.deviceAuthReconnectConfirmBody'));
      assert.ok(authCardSrc.includes("style: 'cancel'"));
      assert.ok(authCardSrc.includes('onPress: onReconnectConfirm'));
      assert.ok(authCardSrc.includes('showExpiredAuth ?'));
      assert.ok(authCardSrc.includes('s.deviceAuthExpiredBody'));

      for (const relPath of [
        ['app', '(tabs)', 'index.tsx'],
        ['app', '(tabs)', 'history.tsx'],
        ['app', 'report', '[id].tsx'],
        ['app', 'clause', '[scanId]', '[findingId].tsx'],
      ]) {
        const src = fs.readFileSync(path.join(mobileRoot, ...relPath), 'utf8');
        assert.ok(src.includes('<AuthErrorCard'), `${relPath.join('/')} must render AuthErrorCard`);
        assert.ok(
          src.includes('reconnectAsNewDevice'),
          `${relPath.join('/')} must wire reconnectAsNewDevice`
        );
      }

      const appCtxSrc = fs.readFileSync(path.join(mobileRoot, 'context', 'AppContext.tsx'), 'utf8');
      assert.ok(appCtxSrc.includes('reconnectingRef.current'));
      assert.ok(appCtxSrc.includes('identityEpochRef.current'));
      assert.ok(appCtxSrc.includes('err.status === 401'));
      assert.ok(appCtxSrc.includes('setScansLoading(false)'));
      assert.ok(!appCtxSrc.includes('clearDeviceCredentials('));

      const cameraSrc = fs.readFileSync(path.join(mobileRoot, 'app', 'camera.tsx'), 'utf8');
      assert.ok(cameraSrc.includes('authResult.ok'));
      assert.ok(cameraSrc.includes('authResult.deviceId'));
      assert.ok(cameraSrc.includes('s.deviceAuthReconnectConfirmBody'));
    });

    console.log(`\nALL ${passed} WAVE 2 VERIFICATION CHECKS PASSED.`);
  } finally {
    fs.rmSync(outDir, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
