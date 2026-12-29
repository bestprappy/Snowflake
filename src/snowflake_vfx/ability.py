"""Install one reversible ability in an XML place copy. Never write the input."""
from pathlib import Path
from xml.etree import ElementTree as ET

from . import project, roblox
from .diagnostics import SnowflakeError
from .roblox import Node

MARK = "SnowflakeAbility_v1"
PARENTS = ("ReplicatedStorage", "ServerScriptService", "StarterPlayer/StarterPlayerScripts")


def _label(item):
    return item.findtext("Properties/string[@name='Name']")


def _value_of(folder, key):
    return next(item.findtext("Properties/string[@name='Value']") for item in folder.findall("Item")
                if _label(item) == key)


def package(result, key, cooldown, demo=False):
    name = "Snowflake_" + result.effect.name
    config = {"key": key, "cooldown": cooldown, "seconds": result.effect.seconds}
    if result.effect.chain:
        config["demo"] = demo
        config["chain"] = result.effect.chain.model_dump()
        config["chain"]["count"] = max(getattr(layer, "hop", None) or 0 for layer in result.effect.layers)
    shared = Node("Folder", name, children=[
        Node("StringValue", "Hotkey", [("string", "Value", key)]),
        result.module, Node("RemoteEvent", "Cast"), roblox.module("Settings", "return " + roblox.luau(config)),
    ])

    def script(cls, side):
        source = (roblox.RUNTIME / f"Ability.{side}.luau").read_text(encoding="utf8")
        return Node(cls, name, [("ProtectedString", "Source", source)])

    nodes = [shared, script("Script", "server"), script("LocalScript", "client")]
    for node in nodes:
        node.children.append(Node("StringValue", MARK, [("string", "Value", name)]))
    return ET.fromstring(roblox.to_xml(nodes))


def transform(place: Path | None, name: str, bundle=None, stage=None):
    if place:
        if place.suffix.lower() != ".rbxlx":
            raise SnowflakeError.make("SF005", "Choose a Roblox XML place (.rbxlx)")
        try:
            root = ET.parse(project.inside(place)).getroot()
        except (OSError, ET.ParseError) as exc:
            raise SnowflakeError.make("SF005", f"Cannot read the XML place: {exc}") from exc
        if root.tag != "roblox":
            raise SnowflakeError.make("SF005", "Expected a Roblox place")
    else:
        root = ET.fromstring(stage)
        for item in list(root.findall("Item")):
            if item.get("class") not in ("Workspace", "Lighting"):
                root.remove(item)
    prefix = "Snowflake_" + name
    refs = {e.get("referent") for e in root.iter("Item")}

    def number(node):
        for obj in node.iter("Item"):
            ref = "SF" + str(len(refs))
            while ref in refs:
                ref += "x"
            obj.set("referent", ref)
            refs.add(ref)

    for index, path in enumerate(PARENTS):
        parent = root
        for cls in path.split("/"):
            service = parent.find(f"Item[@class='{cls}']")
            if service is None:
                service = ET.fromstring(roblox.to_xml([Node(cls, cls)]))[0]
                number(service)
                parent.append(service)
            parent = service
        if index == 0 and bundle is not None:
            used = set()
            for item in parent.findall("Item[@class='Folder']"):
                props = {_label(c): c.findtext("Properties/string[@name='Value']") for c in item.findall("Item")}
                if props.get(MARK) != _label(item) or MARK not in props:
                    continue
                if props.get("Hotkey") == _value_of(bundle[0], "Hotkey"):
                    raise SnowflakeError.make("SF004", "Hotkey already installed. Choose another --key")
                used.add(props.get("Slot", "1"))
            slot = next(i for i in range(1, len(used) + 2) if str(i) not in used)
            control = Node("StringValue", "Slot", [("string", "Value", str(slot))])
            bundle[0].append(ET.fromstring(roblox.to_xml([control]))[0])
        existing = [obj for obj in parent.findall("Item") if _label(obj) == prefix]
        if bundle is None:
            if len(existing) != 1 or not any(
                _label(c) == MARK and c.findtext("Properties/string[@name='Value']") == prefix
                for c in existing[0].findall("Item[@class='StringValue']")
            ):
                raise SnowflakeError.make("SF005", f"Missing or unowned {prefix} in {path}")
            parent.remove(existing[0])
        elif existing:
            raise SnowflakeError.make("SF004", f"Name collision in {path}: {prefix}")
        else:
            number(bundle[index])
            parent.append(bundle[index])
    return ET.tostring(root, encoding="utf-8")
