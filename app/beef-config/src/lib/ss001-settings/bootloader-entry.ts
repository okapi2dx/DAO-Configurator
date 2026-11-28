import { hardwareBringupApproved } from './hardware-bringup';

/**
 * Intentionally no USB request is implemented here. The physical entry command
 * and its acknowledgement must be established from device/loader evidence.
 */
export function bootloaderEntryAvailability(approved = hardwareBringupApproved): {
  available: boolean;
  reason: string;
} {
  return approved
    ? { available: false, reason: 'ブートローダー起動コマンドと応答確認手順が未確定です。' }
    : { available: false, reason: '実機bring-upとブートローダー起動コマンドの検証待ちです。' };
}

export async function requestBootloaderEntry(): Promise<never> {
  throw new Error(bootloaderEntryAvailability().reason);
}
