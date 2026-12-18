// ClashGuard: keep local names and AI endpoints ahead of broad keyword rules.
function main(config, profileName) {
  if (!Array.isArray(config.rules) || !Array.isArray(config["proxy-groups"]) ||
      !config["proxy-groups"].some(function (g) { return g.name === "Proxy"; })) return config;
  var first = [
    "DOMAIN-SUFFIX,localhost,DIRECT",
    "DOMAIN-SUFFIX,local,DIRECT",
    "DOMAIN-SUFFIX,lan,DIRECT",
    "DOMAIN-SUFFIX,home.arpa,DIRECT",
    "DOMAIN-SUFFIX,chatgpt.com,Proxy",
    "DOMAIN-SUFFIX,openai.com,Proxy",
    "DOMAIN-SUFFIX,oaistatic.com,Proxy",
    "DOMAIN-SUFFIX,oaiusercontent.com,Proxy",
    "DOMAIN-SUFFIX,antigravity.google,Proxy",
    "DOMAIN-SUFFIX,aicode.googleapis.com,Proxy",
    "DOMAIN-SUFFIX,jetski-webchannel.googleapis.com,Proxy",
    "DOMAIN-SUFFIX,daily-cloudcode-pa.googleapis.com,Proxy",
    "DOMAIN-SUFFIX,cloudcode-pa.googleapis.com,Proxy",
    "DOMAIN-SUFFIX,generativelanguage.googleapis.com,Proxy"
  ];
  config.rules = first.concat(config.rules.filter(function (r) { return first.indexOf(r) < 0; }));
  return config;
}