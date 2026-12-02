// Drapeaux : nom de pays (en anglais, comme dans Metal Archives) → code ISO. Image via flagcdn.com.
// (les émojis de drapeaux ne s'affichent pas sous Windows, d'où les images)
const COUNTRY_ISO = {
  "afghanistan":"af","albania":"al","algeria":"dz","andorra":"ad","angola":"ao","argentina":"ar","armenia":"am","aruba":"aw","australia":"au","austria":"at",
  "azerbaijan":"az","bahamas":"bs","bahrain":"bh","bangladesh":"bd","barbados":"bb","belarus":"by","belgium":"be","belize":"bz","benin":"bj","bermuda":"bm",
  "bhutan":"bt","bolivia":"bo","bosnia and herzegovina":"ba","botswana":"bw","brazil":"br","brunei":"bn","bulgaria":"bg","burkina faso":"bf","cambodia":"kh",
  "cameroon":"cm","canada":"ca","cape verde":"cv","cayman islands":"ky","chile":"cl","china":"cn","colombia":"co","costa rica":"cr","croatia":"hr","cuba":"cu",
  "curacao":"cw","cyprus":"cy","czech republic":"cz","czechia":"cz","democratic republic of the congo":"cd","denmark":"dk","dominican republic":"do",
  "ecuador":"ec","egypt":"eg","el salvador":"sv","estonia":"ee","eswatini":"sz","ethiopia":"et","faroe islands":"fo","fiji":"fj","finland":"fi","france":"fr",
  "french polynesia":"pf","georgia":"ge","germany":"de","ghana":"gh","gibraltar":"gi","greece":"gr","greenland":"gl","guadeloupe":"gp","guam":"gu",
  "guatemala":"gt","guernsey":"gg","haiti":"ht","honduras":"hn","hong kong":"hk","hungary":"hu","iceland":"is","india":"in","indonesia":"id","iran":"ir",
  "iraq":"iq","ireland":"ie","isle of man":"im","israel":"il","italy":"it","ivory coast":"ci","jamaica":"jm","japan":"jp","jersey":"je","jordan":"jo",
  "kazakhstan":"kz","kenya":"ke","kosovo":"xk","kuwait":"kw","kyrgyzstan":"kg","laos":"la","latvia":"lv","lebanon":"lb","lesotho":"ls","liberia":"lr",
  "libya":"ly","liechtenstein":"li","lithuania":"lt","luxembourg":"lu","macao":"mo","madagascar":"mg","malaysia":"my","maldives":"mv","mali":"ml","malta":"mt",
  "martinique":"mq","mauritius":"mu","mexico":"mx","moldova":"md","monaco":"mc","mongolia":"mn","montenegro":"me","morocco":"ma","mozambique":"mz",
  "myanmar":"mm","namibia":"na","nepal":"np","netherlands":"nl","new caledonia":"nc","new zealand":"nz","nicaragua":"ni","nigeria":"ng","north korea":"kp",
  "north macedonia":"mk","norway":"no","oman":"om","pakistan":"pk","palestine":"ps","panama":"pa","papua new guinea":"pg","paraguay":"py","peru":"pe",
  "philippines":"ph","poland":"pl","portugal":"pt","puerto rico":"pr","qatar":"qa","reunion":"re","romania":"ro","russia":"ru","rwanda":"rw","san marino":"sm",
  "saudi arabia":"sa","senegal":"sn","serbia":"rs","singapore":"sg","slovakia":"sk","slovenia":"si","south africa":"za","south korea":"kr","south sudan":"ss",
  "spain":"es","sri lanka":"lk","sudan":"sd","suriname":"sr","svalbard":"sj","sweden":"se","switzerland":"ch","syria":"sy","taiwan":"tw","tajikistan":"tj",
  "tanzania":"tz","thailand":"th","trinidad and tobago":"tt","tunisia":"tn","turkey":"tr","turkmenistan":"tm","uganda":"ug","ukraine":"ua",
  "united arab emirates":"ae","united kingdom":"gb","united states":"us","uruguay":"uy","uzbekistan":"uz","vatican city":"va","venezuela":"ve","vietnam":"vn",
  "virgin islands":"vi","yemen":"ye","zambia":"zm","zimbabwe":"zw","aland islands":"ax","england":"gb-eng","scotland":"gb-sct","wales":"gb-wls","yugoslavia":"rs"
};
const flagImg = (country) => {
  const k = String(country || "").trim().toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""), iso = COUNTRY_ISO[k];
  return iso ? `<img class="flag" src="https://flagcdn.com/24x18/${iso}.png" srcset="https://flagcdn.com/48x36/${iso}.png 2x" width="18" height="14" alt="" loading="lazy" onerror="this.remove()">` : "";
};
