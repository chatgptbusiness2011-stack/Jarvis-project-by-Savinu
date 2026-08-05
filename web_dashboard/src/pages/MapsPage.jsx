import { Map } from 'lucide-react';
import HudEmbed from '../components/HudEmbed';

const MapsPage = () => (
  <HudEmbed
    page="maps.html"
    icon={Map}
    title="Atlas Maps"
    sub="Key-free OSM intelligence · search, nearby scan, routing on a MapLibre globe"
  />
);

export default MapsPage;
