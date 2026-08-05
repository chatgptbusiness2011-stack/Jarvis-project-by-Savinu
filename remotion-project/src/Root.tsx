import React from "react";
import { Composition } from "remotion";
import * as __mod_elonMuskProfile from './compositions/elonMuskProfile';
const Comp_elonMuskProfile = __mod_elonMuskProfile['elonMuskProfile'] || __mod_elonMuskProfile.elonMuskProfile || __mod_elonMuskProfile.default || Object.values(__mod_elonMuskProfile).find(v => typeof v === 'function');

export const Root: React.FC = () => {
  return (
    <>
      <Composition
        id="elonMuskProfile"
        component={Comp_elonMuskProfile}
        durationInFrames={900}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={{}}
      />
    </>
  );
};
