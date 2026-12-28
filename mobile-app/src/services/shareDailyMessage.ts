type Message = { texto: string; whatsapp_url: string };
type SharePort = {
  platform: string;
  webShare?: (content: { text: string }) => Promise<unknown>;
  nativeShare: (content: { message: string }) => Promise<unknown>;
  openUrl: (url: string) => Promise<unknown>;
};

/** Native share sheets expose installed sharing apps; WhatsApp owns chat selection. */
export async function shareDailyMessage(message: Message, port: SharePort): Promise<'shared' | 'cancelled' | 'link'> {
  if (port.platform === 'web') {
    if (port.webShare) {
      try {
        // Invoked directly in the user's click, preserving transient activation.
        await port.webShare({ text: message.texto });
        return 'shared';
      } catch (error) {
        if (error && typeof error === 'object' && 'name' in error && error.name === 'AbortError') return 'cancelled';
        throw error;
      }
    }
    await port.openUrl(message.whatsapp_url);
    return 'link';
  }
  const result = await port.nativeShare({ message: message.texto });
  if (result && typeof result === 'object' && 'action' in result && result.action === 'dismissedAction') return 'cancelled';
  return 'shared';
}
