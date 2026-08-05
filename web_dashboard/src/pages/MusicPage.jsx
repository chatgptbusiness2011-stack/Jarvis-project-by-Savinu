import { Music } from 'lucide-react';
import HudEmbed from '../components/HudEmbed';

const MusicPage = () => (
  <HudEmbed
    page="music.html"
    icon={Music}
    title="Music Lab"
    sub="Local generation · Stable Audio & ACE-Step · live jobs, lyrics assistant, library"
  />
);

export default MusicPage;
