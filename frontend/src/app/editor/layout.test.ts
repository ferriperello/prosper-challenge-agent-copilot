import { CARD, freeSpot } from './layout';

describe('freeSpot', () => {
  it('centres the card on the point when nothing is there', () => {
    expect(freeSpot({ x: 500, y: 300 }, [])).toEqual({
      x: 500 - CARD.width / 2,
      y: 300 - CARD.height / 2,
    });
  });

  it('moves to the nearest spot clear of an existing card', () => {
    const existing = { x: 380, y: 252 };
    const spot = freeSpot({ x: 500, y: 300 }, [existing]);
    const clear =
      Math.abs(spot.x - existing.x) >= CARD.width + 24 ||
      Math.abs(spot.y - existing.y) >= CARD.height + 24;
    expect(clear).toBe(true);
    // Near the wanted spot, not across the canvas.
    expect(Math.hypot(spot.x - existing.x, spot.y - existing.y)).toBeLessThan(400);
  });
});
