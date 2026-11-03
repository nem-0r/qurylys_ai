import { describe, expect, it } from "vitest";
import { scalePdfBbox } from "./bbox";

describe("scalePdfBbox", () => {
  it("scales points to CSS pixels without flipping the top-left origin", () => {
    expect(scalePdfBbox([60, 120, 240, 150], 600, 800, 900)).toEqual({
      left: 90,
      top: 180,
      width: 270,
      height: 45,
    });
  });

  it("scales uniformly by width even for an already rotated landscape page", () => {
    expect(scalePdfBbox([80, 30, 160, 90], 800, 600, 400)).toEqual({
      left: 40,
      top: 15,
      width: 40,
      height: 30,
    });
  });

  it("accepts a rectangle reaching all four page edges", () => {
    expect(scalePdfBbox([0, 0, 600, 800], 600, 800, 300)).toEqual({
      left: 0,
      top: 0,
      width: 300,
      height: 400,
    });
  });

  it.each([
    [0, 800, 400],
    [600, 0, 400],
    [600, 800, 0],
    [-600, 800, 400],
    [600, 800, Infinity],
    [NaN, 800, 400],
  ])(
    "rejects invalid page or rendered dimensions (%s, %s, %s)",
    (w, h, rendered) => {
      expect(() => scalePdfBbox([10, 10, 20, 20], w, h, rendered)).toThrow(
        RangeError,
      );
    },
  );

  it.each([
    [-1, 0, 20, 20],
    [0, -1, 20, 20],
    [0, 0, 601, 20],
    [0, 0, 20, 801],
    [20, 0, 10, 20],
    [0, 20, 20, 10],
    [0, 0, 0, 20],
    [0, 0, 20, 0],
    [NaN, 0, 20, 20],
  ] as const)("rejects invalid rectangle %j", (...bbox) => {
    expect(() => scalePdfBbox(bbox, 600, 800, 400)).toThrow(RangeError);
  });
});
