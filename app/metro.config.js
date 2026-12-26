// Expo's Metro config, plus the packed frame sequences of the 3D visuals (assets/visuals/*.frames,
// see src/ui/visuals/framePack.ts) as bundled assets.
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);
config.resolver.assetExts.push('frames');

module.exports = config;
