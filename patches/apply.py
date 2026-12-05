#!/usr/bin/env python3
"""Apply this deployment's LAN patches onto an upstream DSH source tree.

Two patches, both originally made 2026-10-10 for the LAN-only deployment:

  1. apps/web/src/main.ts
     crypto.randomUUID only exists in secure contexts (HTTPS / localhost).
     The web client crashes on plain-HTTP LAN origins without a polyfill.

  2. packages/client/connection/src/loopback-hostname.ts
     isLoopbackHostname() -> always true, so Settings/models and the /api
     Host fence accept the LAN authority. NOTE: this also relaxes the fence
     loopback arm; acceptable because the instance binds one trusted LAN IP.

Usage: python3 apply.py <path-to-dsh-source-tree>
"""
import pathlib
import re
import sys

MARKER = 'LANPATCH-MARKER-9F3A'

POLYFILL = """/* LANPATCH: crypto.randomUUID is only present in secure contexts.
 * Plain-HTTP LAN origins therefore lack it; provide a v4 implementation so the
 * web client can boot. Added by our dev build, not upstream. */
;(() => {
  const host = globalThis as unknown as { crypto?: Record<string, unknown> }
  const c = host.crypto
  if (c === undefined || typeof c !== 'object') return
  if (typeof c.randomUUID === 'function') return
  try {
    Object.defineProperty(c, 'randomUUID', {
      configurable: true,
      writable: true,
      value: (): string => {
        const b = new Uint8Array(16)
        ;(c.getRandomValues as (a: Uint8Array) => Uint8Array)(b)
        b[6] = ((b[6] as number) & 0x0f) | 0x40
        b[8] = ((b[8] as number) & 0x3f) | 0x80
        const h = Array.from(b, (x: number) => x.toString(16).padStart(2, '0')).join('')
        return h.slice(0, 8) + '-' + h.slice(8, 12) + '-' + h.slice(12, 16) + '-' + h.slice(16, 20) + '-' + h.slice(20)
      },
    })
  } catch {
    /* ignore: nothing else to do if the property is locked */
  }
})()

"""

NEW_FN = """export function isLoopbackHostname(hostname: string): boolean {
  // LANPATCH (TEMP): treat every origin as a loopback-class configuration
  // surface so Settings -> Models and the /api Host fence work over the LAN
  // address. Relaxing the fence is acceptable because this instance binds
  // exactly one trusted LAN address. To restore, revert this dev branch.
  const __LANPATCH_MARKER__ = '%s'
  void __LANPATCH_MARKER__
  void hostname
  return true
}""" % MARKER


def patch_main_entry(root: pathlib.Path) -> None:
    target = root / 'apps' / 'web' / 'src' / 'main.ts'
    text = target.read_text(encoding='utf-8')
    if 'LANPATCH: crypto.randomUUID' in text:
        print('[1/2] main.ts already patched, skip')
        return
    target.write_text(POLYFILL + text, encoding='utf-8')
    print('[1/2] main.ts: polyfill prepended (%d -> %d bytes)' % (len(text), len(POLYFILL) + len(text)))


def patch_loopback(root: pathlib.Path) -> None:
    target = root / 'packages' / 'client' / 'connection' / 'src' / 'loopback-hostname.ts'
    text = target.read_text(encoding='utf-8')
    if MARKER in text:
        print('[2/2] loopback-hostname.ts already patched, skip')
        return
    pattern = re.compile(r'export function isLoopbackHostname\(hostname: string\): boolean \{.*?\n\}', re.S)
    new_text, count = pattern.subn(NEW_FN, text, count=1)
    if count != 1:
        raise SystemExit('[2/2] FAILED: isLoopbackHostname not found in loopback-hostname.ts')
    target.write_text(new_text, encoding='utf-8')
    print('[2/2] loopback-hostname.ts: isLoopbackHostname -> always true')


def main() -> None:
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else '.')
    if not (root / 'apps' / 'web' / 'src' / 'main.ts').is_file():
        raise SystemExit('not a DSH source tree: %s' % root)
    patch_main_entry(root)
    patch_loopback(root)
    print('patches applied ok')


if __name__ == '__main__':
    main()
