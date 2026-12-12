# Pagecraft PDF Studio — Frontend

This is the Next.js frontend for Pagecraft PDF Studio. It includes the PDF merge, page-range trim, full-document preview, and insert-at-position workflows.

## Start locally

```bash
cp .env.example .env.local
npm ci
npm run dev
```

The default API rewrite targets `http://localhost:8000`. Set `API_INTERNAL_URL` when your backend runs at a different origin. Set `NEXT_PUBLIC_API_URL` when browser requests should go directly to a separately hosted backend.

Run `npm run typecheck` and `npm run build` after installing the dependencies. The frontend ZIP does not include `node_modules`.
