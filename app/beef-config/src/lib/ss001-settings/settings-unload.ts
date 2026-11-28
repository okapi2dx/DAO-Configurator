/** Request the browser's standard close/reload confirmation for unfinished edits. */
export function guardSettingsUnload(event: BeforeUnloadEvent, unsaved: boolean): void {
  if (!unsaved) return;
  event.preventDefault();
  event.returnValue = '';
}
