// Sign-in for the end-to-end runs. A fresh install requires an admin
// account before anything works, so every spec makes sure it exists and
// signs its page in. The password is only for these throwaway test runs.

export const E2E_PASSWORD = 'e2e-admin-password';

// Create the admin account if it isn't there yet, then sign this request
// context in. Its cookie then rides along on later requests.
export async function ensureAccount(request) {
  const status = await (await request.get('/api/security/status')).json();
  if (!status.has_password) {
    await request.post('/api/security/password', { data: { new_password: E2E_PASSWORD } });
  }
  await request.post('/api/security/login', { data: { password: E2E_PASSWORD } });
}

// Sign a page's browser context in (page.request shares its cookies).
export async function signIn(page) {
  await page.request.post('/api/security/login', { data: { password: E2E_PASSWORD } });
}
