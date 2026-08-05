import { Routes, Route, Navigate } from 'react-router-dom';
import { getCastSession } from './config';

import Landing from './pages/Landing';
import Login from './pages/Login';
import AppShell from './components/AppShell';

import Overview from './pages/Overview';
import Chat from './pages/Chat';
import Vision from './pages/Vision';
import Screen from './pages/Screen';
import Mind from './pages/Mind';
import CodeAgent from './pages/CodeAgent';
import Sandbox from './pages/Sandbox';
import MapsPage from './pages/MapsPage';
import MusicPage from './pages/MusicPage';
import BusinessPage from './pages/BusinessPage';
import ForgePage from './pages/ForgePage';
import XRayPage from './pages/XRayPage';
import AirCameraPage from './pages/AirCameraPage';
import Reminders from './pages/Reminders';
import Videos from './pages/Videos';
import Connectors from './pages/Connectors';
import SystemPage from './pages/SystemPage';

function App() {
  // A cast display (?cast=<id>) skips landing/login entirely.
  const isCast = !!getCastSession();

  return (
    <>
      <div className="ambient" />
      <div className="scanlines" />
      <Routes>
        <Route path="/" element={isCast ? <Navigate to="/app" replace /> : <Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/app" element={<AppShell />}>
          <Route index element={<Overview />} />
          <Route path="chat" element={<Chat />} />
          <Route path="vision" element={<Vision />} />
          <Route path="screen" element={<Screen />} />
          <Route path="mind" element={<Mind />} />
          <Route path="code" element={<CodeAgent />} />
          <Route path="sandbox" element={<Sandbox />} />
          <Route path="maps" element={<MapsPage />} />
          <Route path="music" element={<MusicPage />} />
          <Route path="business" element={<BusinessPage />} />
          <Route path="forge" element={<ForgePage />} />
          <Route path="xray" element={<XRayPage />} />
          <Route path="aircam" element={<AirCameraPage />} />
          <Route path="reminders" element={<Reminders />} />
          <Route path="videos" element={<Videos />} />
          <Route path="connectors" element={<Connectors />} />
          <Route path="system" element={<SystemPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
}

export default App;
