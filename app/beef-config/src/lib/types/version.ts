export function formatDisplayVersion(version: string): string {
  const match = /^v?(\d+)\.(\d+)(?:\.(\d+))?$/i.exec(version.trim());
  if (!match) return version;

  const [, major, minor, patch = '0'] = match;
  // Release V1.01 is SemVer 1.0.1 in npm/Electron and firmware metadata.
  if (match[3] !== undefined && Number(minor) === 0) {
    return `V${major}.${String(Number(patch)).padStart(2, '0')}`;
  }
  const base = `V${major}.${minor.padStart(2, '0')}`;
  return Number(patch) === 0 ? base : `${base}.${Number(patch)}`;
}
