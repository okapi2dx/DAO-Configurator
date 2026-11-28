// See https://kit.svelte.dev/docs/types#app
// for information about these interfaces
declare global {
	interface Window {
		beefNative?: {
			getWindowVisibility?: () => Promise<boolean>;
			onWindowVisibility?: (callback: (visible: boolean) => void) => () => void;
			selectFirmware(): Promise<{ name: string; bytes: number; commitHash: string | null; version: string | null } | null>;
			flashFirmware(): Promise<{
				success: boolean;
				exitCode: number | null;
				restartSuccess: boolean;
				restartExitCode: number | null;
			}>;
			selectSS001Firmware(): Promise<{ name: string; bytes: number; version: string; verified: boolean; updaterName: string } | null>;
			launchSS001Updater(): Promise<{ success: boolean }>;
			monitorSS001Phases?: (callback: (sample: number | null) => void) => () => void;
			readSS001Deadzone?: () => Promise<{ pulses: number; gain: number; persistent: boolean; gainMilli?: number; holdMs?: number; debounceMs?: number[]; sensorAB: number | null; reverse: boolean | null; digital: boolean | null }>;
			setSS001Deadzone?: (pulses: number) => Promise<{ pulses: number; gain: number; persistent: boolean; gainMilli?: number; holdMs?: number; debounceMs?: number[]; sensorAB: number | null; reverse: boolean | null; digital: boolean | null }>;
			setSS001Gain?: (gain: number) => Promise<{ pulses: number; gain: number; persistent: boolean; gainMilli?: number; holdMs?: number; debounceMs?: number[]; sensorAB: number | null; reverse: boolean | null; digital: boolean | null }>;
			setSS001Reverse?: (reverse: boolean) => Promise<{ pulses: number; gain: number; persistent: boolean; gainMilli?: number; holdMs?: number; debounceMs?: number[]; sensorAB: number | null; reverse: boolean | null; digital: boolean | null }>;
			setSS001Digital?: (digital: boolean) => Promise<{ pulses: number; gain: number; persistent: boolean; gainMilli?: number; holdMs?: number; debounceMs?: number[]; sensorAB: number | null; reverse: boolean | null; digital: boolean | null }>;
			setSS001Timing?: (field: number, value: number) => Promise<{ pulses: number; gain: number; persistent: boolean; gainMilli?: number; holdMs?: number; debounceMs?: number[]; sensorAB: number | null; reverse: boolean | null; digital: boolean | null }>;
			restartDfu(): Promise<{ success: boolean; exitCode: number | null }>;
			authorizeUsbMode?(): Promise<number>;
			authorizeHidIdentity(identity: { vendorId: number; productId: number }): Promise<number>;
			getVersion(): Promise<string>;
			checkForUpdates(): Promise<{
				currentVersion: string;
				latestVersion: string;
				releaseUrl: string;
				updateAvailable: boolean;
			} | null>;
            checkForFirmwareUpdates(board: 'rp2354b' | 'at90', version: string): Promise<{
                board: 'rp2354b' | 'at90'; currentVersion: string; latestVersion: string;
                releaseUrl: string; updateAvailable: boolean;
            } | null>;
			openUpdate(url: string): Promise<void>;
			onLog(callback: (text: string) => void): () => void;
		};
	}
	namespace App {
		// interface Error {}
		// interface Locals {}
		// interface PageData {}
		// interface PageState {}
		// interface Platform {}
	}
}

export {};
