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
    const rnStubs = {
      'react-native': { Platform: { OS: 'ios' } },
      'expo-image-manipulator': {
        ImageManipulator: { manipulate: () => { throw new Error('stubbed in verify-wave2'); } },
        SaveFormat: { JPEG: 'jpeg' },
      },
      'expo-crypto': { randomUUID: () => '00000000-0000-4000-8000-000000000000' },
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

    // 4. API client enforces CONFIG_ERROR when live mode has blank baseUrl
    await check('live mode with empty API URL throws CONFIG_ERROR (no silent mock)', async () => {
      const client = apiMod.createApiClient({ baseUrl: '', useMock: false });
      assert.equal(client.isConfigured, false);
      await assert.rejects(
        () => client.listScans('dev-1'),
        (err) => err instanceof apiMod.ApiError && err.code === 'CONFIG_ERROR' && err.retryable === false
      );
    });

    // 5. GET /api/scans and GET /api/scans/{id} MUST include ?device_id=
    await check('GET /api/scans and GET /api/scans/{id} include ?device_id= and resolve media URLs', async () => {
      const calls = [];
      const sampleReport = {
        ...mockMod.MOCK_SCAN_REPORTS[0],
        image_urls: ['/api/media/scan-images/dev-1/scan-1/page1.jpg?device_id=dev-1'],
        audio_summary_url: '/api/media/kannada-audio/dev-1/scan-1/summary.wav?device_id=dev-1',
        findings: mockMod.MOCK_SCAN_REPORTS[0].findings.map((f, idx) => ({
          ...f,
          audio_url: idx === 0 ? '/api/media/kannada-audio/dev-1/scan-1/f1.wav?device_id=dev-1' : null,
        })),
      };
      const fakeFetch = async (url, init) => {
        calls.push({ url: String(url), method: init?.method });
        if (String(url).includes('/api/scans?')) {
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
        fetchImpl: fakeFetch,
      });

      const list = await client.listScans('dev-1');
      assert.equal(list.length, 1);
      assert.equal(calls[0].url, 'https://kavach.test/api/scans?device_id=dev-1');
      assert.equal(calls[0].method, 'GET');

      const report = await client.getScanReport('scan/1', 'dev-1');
      assert.equal(calls[1].url, 'https://kavach.test/api/scans/scan%2F1?device_id=dev-1');
      assert.equal(calls[1].method, 'GET');
      assert.equal(
        report.image_urls[0],
        'https://kavach.test/api/media/scan-images/dev-1/scan-1/page1.jpg?device_id=dev-1'
      );
      assert.equal(
        report.audio_summary_url,
        'https://kavach.test/api/media/kannada-audio/dev-1/scan-1/summary.wav?device_id=dev-1'
      );
      assert.equal(
        report.findings[0].audio_url,
        'https://kavach.test/api/media/kannada-audio/dev-1/scan-1/f1.wav?device_id=dev-1'
      );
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
      assert.equal(captured[0].init.headers, undefined);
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
      assert.equal(captured[1].init.headers, undefined);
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
          fetchImpl: async () => ({
            ok: false,
            status,
            text: async () => body,
          }),
        });

      await assert.rejects(
        () => errorClient(404, JSON.stringify({ detail: 'Scan not found.' })).getScanReport('x', 'd'),
        (err) => err instanceof apiMod.ApiError && err.status === 404 && err.message === 'Scan not found.' && err.retryable === false
      );
      await assert.rejects(
        () =>
          errorClient(
            422,
            JSON.stringify({ detail: [{ loc: ['body', 'doc_type'], msg: 'Input should be shop_lease' }] })
          ).listScans('d'),
        (err) =>
          err instanceof apiMod.ApiError &&
          err.status === 422 &&
          err.message.includes('body.doc_type: Input should be shop_lease')
      );
      await assert.rejects(
        () => errorClient(413, '').listScans('d'),
        (err) => err instanceof apiMod.ApiError && err.status === 413 && /too large/i.test(err.message)
      );
      await assert.rejects(
        () => errorClient(502, '').listScans('d'),
        (err) => err instanceof apiMod.ApiError && err.status === 502 && err.retryable === true
      );

      const timeoutClient = apiMod.createApiClient({
        baseUrl: 'https://kavach.test',
        useMock: false,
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
        () => timeoutClient.listScans('d'),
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

    console.log(`\nALL ${passed} WAVE 2 VERIFICATION CHECKS PASSED.`);
  } finally {
    fs.rmSync(outDir, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
