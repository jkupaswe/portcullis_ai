import { defineConfig } from 'vitest/config';

export default defineConfig({
    test: {
        include: ['src/test/unit/**/*.test.ts'],
        exclude: ['src/test/suite/**', 'out/**', 'dist/**'],
        environment: 'node',
        globals: true,
    },
});
