import { describe, expect, it } from 'vitest';
import { zConnectionText } from '../generated/zod.gen';

describe('connection settings on the wire', () => {
  it('preserves international method names and excludes embedded ASCII controls', () => {
    const name = 'GET /залы/🗺 ~';
    expect(zConnectionText.parse(name)).toBe(name);
    const controls = [...Array.from({ length: 32 }, (_, index) => index), 127];
    for (const code of controls) {
      expect(zConnectionText.safeParse('TLS' + String.fromCharCode(code) + '1.3').success).toBe(
        false,
      );
    }
  });
});
