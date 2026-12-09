import type { TranscribedLine, UncertainWord } from "@/features/upload-manuscript/types/upload";

export interface WordSpot {
  start: number;
  left: number;
  right: number;
  top: number;
  bottom: number;
  isExact: boolean;
}

export interface Size {
  width: number;
  height: number;
}

const PADDING_IN_LETTERS = 0.75;

const LINE_HEIGHT_SHARE = 0.2;
const MAX_WORD_WIDTH_SHARE = 0.5;

export function findWordSpots(line: TranscribedLine, words: UncertainWord[]): WordSpot[] {
  const boundary = line.boundary ?? [];
  if (boundary.length < 3 || line.text.length === 0) return [];
  const xs = boundary.map(([x]) => x);
  const lineLeft = Math.min(...xs);
  const lineRight = Math.max(...xs);
  const padding = (PADDING_IN_LETTERS * (lineRight - lineLeft)) / line.text.length;
  const positions =
    line.char_positions?.length === line.text.length ? line.char_positions : undefined;

  return words.map(({ start, end }) => {
    let left: number;
    let right: number;
    if (positions) {
      const letters = positions.slice(start, end).flat();
      left = lineLeft + Math.min(...letters) - padding;
      right = lineLeft + Math.max(...letters) + padding;
    } else {
      const letterWidth = (lineRight - lineLeft) / line.text.length;
      left = lineLeft + start * letterWidth;
      right = lineLeft + end * letterWidth;
    }
    left = Math.max(lineLeft, left);
    right = Math.min(lineRight, right);
    const [top, bottom] = verticalRange(boundary, left, right);
    return { start, left, right, top, bottom, isExact: positions !== undefined };
  });
}

function verticalRange(
  boundary: [number, number][],
  left: number,
  right: number,
): [number, number] {
  const ys: number[] = [];
  boundary.forEach(([x1, y1], i) => {
    const [x2, y2] = boundary[(i + 1) % boundary.length];
    const from = Math.max(left, Math.min(x1, x2));
    const to = Math.min(right, Math.max(x1, x2));
    if (from > to) return;
    if (x1 === x2) {
      ys.push(y1, y2);
      return;
    }
    const yAt = (x: number) => y1 + ((x - x1) / (x2 - x1)) * (y2 - y1);
    ys.push(yAt(from), yAt(to));
  });
  return [Math.min(...ys), Math.max(...ys)];
}

// The zoom and pan that put a word in the middle of the panel. A higher zoom chosen by the
// user is kept, as long as the word fits.
export function zoomToSpot(
  spot: WordSpot,
  view: { page: Size; viewport: Size; fitScale: number; zoom: number; maxZoom: number },
): { zoom: number; pan: { x: number; y: number } } {
  const { page, viewport, fitScale } = view;
  const forHeight =
    (LINE_HEIGHT_SHARE * viewport.height) / Math.max(1, (spot.bottom - spot.top) * fitScale);
  const forWidth =
    (MAX_WORD_WIDTH_SHARE * viewport.width) / Math.max(1, (spot.right - spot.left) * fitScale);
  const zoom = Math.min(
    view.maxZoom,
    Math.max(1, Math.min(forWidth, Math.max(view.zoom, forHeight))),
  );
  // The page is scaled around its middle
  const scale = fitScale * zoom;
  return {
    zoom,
    pan: {
      x: (page.width / 2 - (spot.left + spot.right) / 2) * scale,
      y: (page.height / 2 - (spot.top + spot.bottom) / 2) * scale,
    },
  };
}
