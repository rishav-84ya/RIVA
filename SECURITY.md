# Security notes

## Secrets
Never commit `.env`, Kaggle credentials, Supabase service-role keys, Cloudflare secrets, Hugging Face tokens, or API keys.

The repository contains placeholders only. The uploaded source scan found no recognizable live API keys, JWTs, private keys or credential-bearing URLs. It did contain the development string `riva-local`; this was replaced with environment/secret-backed configuration in the published copy.

## Required protections
- Kaggle Gradio app uses Basic Authentication from `APP_USERNAME` / `APP_PASSWORD`.
- Kaggle direct OpenAI-compatible endpoints require `RIVA_API_KEY`.
- Local bridge protected endpoints require `RIVA_API_KEY`; missing configuration fails closed.
- Cloudflare Worker protected routes require `RIVA_ACCESS_USER` / `RIVA_ACCESS_PASSWORD`; missing credentials fail closed.
- Keep `SUPABASE_KEY` / `SUPABASE_SECRET_KEY` (service-role) only in Kaggle/Cloudflare secret stores.
- Local bridge uses only the Supabase publishable/anon key for narrowly-scoped runtime URL reads.

## If a real key was ever committed
Deleting it from the latest file is not enough. Rotate/revoke the key in its provider dashboard, then remove it from Git history if the repository was public.
