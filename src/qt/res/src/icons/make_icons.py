"""Write the Nember wallet line icons as SVG sources.

One 24x24 stroke icon per name. The wallet recolours most of them at runtime
(only the alpha shape matters); the *_selected side bar icons are drawn with
the amber -> glow gradient because they are shown as they are.
Usage: python3 make_icons.py <out dir for svg sources>
"""
import os, sys

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)

HEX = 'M12 3l7.5 4.25v9.5L12 21l-7.5-4.25v-9.5z'
ICONS = {
    'overview': '<rect x="3.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.8"/>'
                '<rect x="3.5" y="13.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.8"/>',
    'send': '<path d="M7 17L17 7"/><path d="M8 7h9v9"/>',
    'receive': '<path d="M17 7L7 17"/><path d="M16 17H7V8"/>',
    'history': '<path d="M4 8h13"/><path d="M14 5l3 3-3 3"/><path d="M20 16H7"/><path d="M10 13l-3 3 3 3"/>',
    'asset_create': f'<path d="{HEX}"/><path d="M12 9v6M9 12h6"/>',
    'asset_transfer': f'<path d="{HEX}"/><path d="M9 12h6M13 10l2 2-2 2"/>',
    'asset_manage': f'<path d="{HEX}"/><path d="M9 10h6M9 12.5h6M9 15h4"/>',
    'restricted_asset': f'<path d="{HEX}"/><rect x="9.5" y="11.5" width="5" height="4" rx="1"/><path d="M10.5 11.5v-1a1.5 1.5 0 013 0v1"/>',
    'tx_mined': f'<path d="{HEX}"/><path d="M12 12l7.5-4.25M12 12v9M12 12L4.5 7.75"/>',
    'tx_input': '<path d="M17 7L7 17"/><path d="M16 17H7V8"/>',
    'tx_output': '<path d="M7 17L17 7"/><path d="M8 7h9v9"/>',
    'tx_inout': '<path d="M4 8h13"/><path d="M14 5l3 3-3 3"/><path d="M20 16H7"/><path d="M10 13l-3 3 3 3"/>',
    'synced': '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 12.3l2.4 2.4 4.6-5"/>',
    'lock_closed': '<rect x="5" y="11" width="14" height="9.5" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/>',
    'lock_open': '<rect x="5" y="11" width="14" height="9.5" rx="2"/><path d="M8 11V8a4 4 0 017.6-1.7"/>',
    'hd_enabled': '<circle cx="8" cy="12" r="3.5"/><path d="M11.5 12H20M17 12v3M20 12v2.5"/>',
    'hd_enabled_44': '<circle cx="8" cy="12" r="3.5"/><path d="M11.5 12H20M17 12v3M20 12v2.5"/>',
    'hd_disabled': '<circle cx="8" cy="12" r="3.5"/><path d="M11.5 12H20M17 12v3M20 12v2.5"/><path d="M4 4l16 16"/>',
    'warning': '<path d="M12 4l9 16H3z"/><path d="M12 10v4.5"/><path d="M12 17.3v.2"/>',
    'network_disabled': '<path d="M4 19v-3M9 19v-6M14 19V9M19 19V5" opacity=".35"/><path d="M3 4l18 16"/>',
}
# Signal bars: the first n bars full, the rest faint.
for n in range(5):
    bars = []
    for i, (x, top) in enumerate([(4, 16), (9, 13), (14, 9), (19, 5)]):
        op = '' if i < n else ' opacity=".3"'
        bars.append(f'<path d="M{x} 19V{top}"{op}/>')
    ICONS[f'connect{n}'] = ''.join(bars)

SIDEBAR = ['overview', 'send', 'receive', 'history', 'asset_create', 'asset_transfer', 'asset_manage', 'restricted_asset']

HEAD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{stroke}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">'
GRAD = ('<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#F5A524"/><stop offset="1" stop-color="#FF6A2B"/></linearGradient></defs>')

for name, body in ICONS.items():
    with open(os.path.join(OUT, f'{name}.svg'), 'w', newline='\n') as f:
        f.write(HEAD.format(stroke='#FFFFFF') + body + '</svg>\n')
for name in SIDEBAR:
    with open(os.path.join(OUT, f'{name}_selected.svg'), 'w', newline='\n') as f:
        f.write(HEAD.format(stroke='url(#g)') + GRAD + ICONS[name] + '</svg>\n')
print(len(os.listdir(OUT)), 'svg files')
