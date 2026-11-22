import { setNonce } from 'get-nonce';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { RouterProvider } from 'react-router';

import { AppProviders } from '@/app/providers/AppProviders';
import { createAppRouter } from '@/app/router/router';
import { readCspNonce } from '@/lib/nonce';

import '@/styles/index.css';

// Radix's scroll lock injects a <style> tag; under the CSP it needs the request nonce.
const nonce = readCspNonce();
if (nonce) setNonce(nonce);

const root = document.getElementById('root');
if (!root) throw new Error('Missing #root element');

createRoot(root).render(
  <StrictMode>
    <AppProviders>
      <RouterProvider router={createAppRouter()} />
    </AppProviders>
  </StrictMode>,
);
