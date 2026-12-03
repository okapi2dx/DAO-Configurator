import tailwindcss from '@tailwindcss/vite';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';
import adapter from '@sveltejs/adapter-static';
import { vitePreprocess } from '@sveltejs/vite-plugin-svelte';

export default defineConfig({
	plugins: [sveltekit({
		alias: { '$lib': 'src/lib' },
		adapter: adapter({ fallback: '404.html' }),
		preprocess: vitePreprocess({ style: { configLoader: 'native' } }),
		paths: { base: (process.argv.includes('dev') ? '' : (process.env.BASE_PATH ?? '')) as '' | `/${string}` }
	}), tailwindcss()]
});
