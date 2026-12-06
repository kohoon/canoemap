// One strong-consistency record per pseudonymous account, independent of browser storage.
export const CHANNEL_WELCOME_VERSION = 1;
export class ChannelWelcomeState {
  constructor(state) { this.state = state; }
  async fetch(request) {
    if (request.method !== 'POST' || new URL(request.url).pathname !== '/claim') return new Response(null, {status: 405});
    return this.state.blockConcurrencyWhile(async () => {
      const key = 'channel-welcome-v' + CHANNEL_WELCOME_VERSION;
      if (await this.state.storage.get(key)) return Response.json({show: false, version: CHANNEL_WELCOME_VERSION});
      await this.state.storage.put(key, {shownAt: Date.now()});
      return Response.json({show: true, version: CHANNEL_WELCOME_VERSION});
    });
  }
}
