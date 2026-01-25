import { postgres } from 'vite-plugin-db';

export default postgres({
  seed: {
    type: 'sql-script',
    path: 'db/init.sql',
  },
  envPrefix: 'VITE_',
  referrer: 'portcullis',
})
