// Public settings for tests: the same local-stack values as .env.example, so any module that
// reads src/lib/config.ts can be imported under Jest.
process.env.EXPO_PUBLIC_SUPABASE_URL = 'http://127.0.0.1:54321';
process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY = 'test-publishable-key';
process.env.EXPO_PUBLIC_API_URL = 'http://127.0.0.1:8000';
