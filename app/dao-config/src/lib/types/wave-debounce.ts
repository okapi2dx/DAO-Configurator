export type WaveSample = { timestamp: number; buttonIndex: number; pressed: boolean };
export type WaveGap = { start: number; end: number };

// Reconstruct the firmware's first-edge lockout from recorded raw edges.
// The scan period and the initial state across a capture gap are estimates.
export function replayDebounce(samples: readonly WaveSample[], pressUnits: readonly number[],
  releaseUnits: readonly number[], gaps: readonly WaveGap[] = []): WaveSample[] {
  const result: WaveSample[] = [];
  for (let buttonIndex = 0; buttonIndex < 7; buttonIndex++) {
    const edges = samples.filter(sample => sample.buttonIndex === buttonIndex)
      .sort ( (a, b) => a.timestamp - b.timestamp);
    if (!edges.length) continue;
    let accepted = edges[0].pressed;
    let raw = accepted;
    let deadline = edges[0].timestamp;
    let previousTime = edges[0].timestamp;
    result.push({ ...edges[0] });

    function accept(pressed: boolean, timestamp: number) {
      accepted = pressed;
      result.push({ timestamp, buttonIndex, pressed });
      const units = (pressed ? pressUnits : releaseUnits)[buttonIndex] ?? 0;
      deadline = timestamp + Math.max(0, Math.round(units / 10));
    }

    for (const edge of edges.slice(1)) {
      if (gaps.some(gap => gap.end >= previousTime && gap.start <= edge.timestamp)) {
        accepted = edge.pressed;
        raw = edge.pressed;
        deadline = edge.timestamp;
        result.push({ ...edge });
      } else {
        // At the deadline the scan samples the current raw level first.
        if (deadline < edge.timestamp && raw !== accepted) accept(raw, deadline);
        raw = edge.pressed;
        if (edge.timestamp >= deadline && raw !== accepted) accept(raw, edge.timestamp);
      }
      previousTime = edge.timestamp;
    }
    if (raw !== accepted && !gaps.some(gap => gap.end >= previousTime && gap.start <= deadline)) {
      accept(raw, deadline);
    }
  }
  return result.sort((a, b) => a.timestamp - b.timestamp);
}
