/**
 * EAS Build lifecycle guard for release profiles (preview / production).
 *
 * Runs via `eas-build-post-install` (after `npm install`, before Gradle/Metro
 * bundling) so it can compile and execute the REAL production validators
 * (`validateApiBaseUrl` and `parseUseMockEnv`) from `services/api.ts` using the
 * project's installed TypeScript dependency — zero duplicated regex logic and
 * compatible with all Node LTS versions on EAS builders.
 *
 * Never prints EXPO_PUBLIC_API_URL or any secret/environment value.
 */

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

function loadProductionValidators() {
  const outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kavach-eas-guard-'));
  try {
    const program = ts.createProgram(
      [
        path.join(mobileRoot, 'services', 'api.ts'),
        path.join(mobileRoot, 'services', 'mockData.ts'),
      ],
      {
        target: ts.ScriptTarget.ES2022,
        module: ts.ModuleKind.CommonJS,
        moduleResolution: ts.ModuleResolutionKind.Node10,
        esModuleInterop: true,
        strict: true,
        skipLibCheck: true,
        outDir,
        rootDir: mobileRoot,
      }
    );
    const diag = ts.getPreEmitDiagnostics(program);
    if (diag.length > 0) {
      throw new Error('Failed to typecheck production URL validator.');
    }
    const emitResult = program.emit();
    if (emitResult.emitSkipped) {
      throw new Error('Failed to emit production URL validator.');
    }
    const apiMod = require(path.join(outDir, 'services', 'api.js'));
    return {
      validateApiBaseUrl: apiMod.validateApiBaseUrl,
      parseUseMockEnv: apiMod.parseUseMockEnv,
    };
  } finally {
    fs.rmSync(outDir, { recursive: true, force: true });
  }
}

function main() {
  const strictFlag = process.argv.includes('--strict');
  const isEasBuild = process.env.EAS_BUILD === 'true';
  const profile = (process.env.EAS_BUILD_PROFILE ?? '').trim().toLowerCase();

  // Development builds intentionally use Metro / local .env and may use HTTP.
  if (!strictFlag && profile === 'development') {
    console.log('EAS release guard: skipping release URL check for development profile.');
    return;
  }

  // Only enforce on EAS builds, explicit non-development profiles, or --strict.
  if (!strictFlag && !isEasBuild && !profile) {
    console.log('EAS release guard: no EAS release profile detected; skipping.');
    return;
  }

  const { validateApiBaseUrl, parseUseMockEnv } = loadProductionValidators();

  if (parseUseMockEnv(process.env.EXPO_PUBLIC_USE_MOCK)) {
    console.error(
      'EAS release guard failed: EXPO_PUBLIC_USE_MOCK must be false for release builds.'
    );
    process.exit(1);
  }

  const result = validateApiBaseUrl(process.env.EXPO_PUBLIC_API_URL, { isDev: false });
  if (!result.ok) {
    console.error(
      `EAS release guard failed: ${result.reason ?? 'EXPO_PUBLIC_API_URL is invalid for release builds.'}`
    );
    process.exit(1);
  }

  console.log('EAS release guard passed: release API configuration validated.');
}

try {
  main();
} catch (error) {
  const message = error instanceof Error ? error.message : 'Unexpected validation error.';
  console.error(`EAS release guard failed: ${message}`);
  process.exit(1);
}
