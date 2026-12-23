const config = {
  output: 'standalone',
  async rewrites() {
    return [{ source: '/api/:path*', destination: (process.env.API_URL || 'http://127.0.0.1:8000') + '/:path*' }];
  },
  async headers() {
    return [{ source: '/(.*)', headers: [
      { key: 'X-Content-Type-Options', value: 'nosniff' },
      { key: 'X-Frame-Options', value: 'DENY' },
      { key: 'Referrer-Policy', value: 'same-origin' }
    ] }];
  }
};
export default config;
