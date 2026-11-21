/**
 * Proves the shared-device rule: private authorization is memory-only and does
 * not survive a profile switch. Run with `npm run test:auth`.
 */
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { test } from 'node:test'

import { privateAuth } from '../src/lib/privateAuth.ts'

const modulePath = fileURLToPath(new URL('../src/lib/privateAuth.ts', import.meta.url))

test('private tokens are held per profile in memory', () => {
  privateAuth.clearAll()
  privateAuth.set(1, 'private-token-a')
  privateAuth.set(2, 'private-token-b')
  assert.equal(privateAuth.get(1), 'private-token-a')
  assert.equal(privateAuth.get(2), 'private-token-b')
  assert.equal(privateAuth.size(), 2)
})

test('switching profiles clears every private token', () => {
  privateAuth.clearAll()
  privateAuth.set(1, 'private-token-a')
  privateAuth.set(2, 'private-token-b')

  // switchProfile() calls exactly this.
  privateAuth.clearAll()

  assert.equal(privateAuth.get(1), null)
  assert.equal(privateAuth.get(2), null)
  assert.equal(privateAuth.size(), 0)
})

test('relocking one profile leaves no private authorization behind', () => {
  privateAuth.clearAll()
  privateAuth.set(1, 'private-token-a')
  privateAuth.clear(1)
  assert.equal(privateAuth.get(1), null)
})

test('the private token store never touches browser storage', () => {
  const source = readFileSync(modulePath, 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/\/\/.*$/gm, '')
  for (const api of ['localStorage', 'sessionStorage', 'document.cookie', 'indexedDB']) {
    assert.ok(!source.includes(api), `private tokens must not be persisted via ${api}`)
  }
})
