import { ScanEye } from 'lucide-react';
import HudEmbed from '../components/HudEmbed';

const XRayPage = () => (
  <HudEmbed
    page="xray.html"
    icon={ScanEye}
    title="X-Ray Scan"
    sub="Vision deep-scan overlay · live analysis"
  />
);

export default XRayPage;
