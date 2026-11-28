import { closeForOffline } from './close-for-offline';

/** Defer teardown until an in-flight operation has finished. */
export class SessionLifecycle {
  disposed = false;
  private readonly current: () => Pick<HIDDevice, 'opened' | 'close'> | null;
  private pendingClose: Pick<HIDDevice, 'opened' | 'close'> | null = null;
  private released = false;
  constructor(current: () => Pick<HIDDevice, 'opened' | 'close'> | null) { this.current = current; }
  dispose(busy: boolean): void {
    if (this.disposed) return;
    // Bind teardown to the session being unmounted, even if current() changes.
    this.pendingClose = this.current();
    this.disposed = true;
    if (!busy) this.release();
  }
  finished(): void {
    if (this.disposed) this.release();
  }
  /** Discard a connection opened by an async handoff after its UI was unmounted. */
  async discardLateConnection(candidate: Pick<HIDDevice, 'opened' | 'close'>): Promise<boolean> {
    if (!this.disposed) return false;
    await closeForOffline(candidate);
    return true;
  }
  private release(): void {
    if (this.released) return;
    this.released = true;
    // Unmount has no UI to report an error to; always consume the rejection.
    void closeForOffline(this.pendingClose).catch(error => console.error('HID接続の終了に失敗しました。', error));
  }
}
