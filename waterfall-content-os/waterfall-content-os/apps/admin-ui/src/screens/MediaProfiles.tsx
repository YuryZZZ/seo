import { useEffect, useState } from 'react';
import { getJson } from '../services/api';

export default function MediaProfilesScreen() {
  const [imageProfiles, setImageProfiles] = useState<any[]>([]);
  const [videoProfiles, setVideoProfiles] = useState<any[]>([]);

  useEffect(() => {
    getJson('/api/registries/media-image-profiles').then(setImageProfiles).catch(console.error);
    getJson('/api/registries/media-video-profiles').then(setVideoProfiles).catch(console.error);
  }, []);

  return (
    <div style={{ padding: 16, display: 'grid', gap: 16 }}>
      <section>
        <h2>Media Image Profiles</h2>
        <pre>{JSON.stringify(imageProfiles, null, 2)}</pre>
      </section>
      <section>
        <h2>Media Video Profiles</h2>
        <pre>{JSON.stringify(videoProfiles, null, 2)}</pre>
      </section>
    </div>
  );
}
