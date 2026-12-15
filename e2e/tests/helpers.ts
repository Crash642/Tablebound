import type { APIRequestContext } from '@playwright/test';

/** Test isolation: each test runs in its own new demo campaign (made active through the public API). */
export async function freshCampaign(request: APIRequestContext): Promise<string> {
  const r = await request.post('/api/campaigns', { data: { name: `e2e ${Date.now()}`, template: 'demo' } });
  const { id } = await r.json();
  await request.post(`/api/campaigns/${id}/activate`);
  return id;
}
