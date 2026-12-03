"""Edit the known Blackboard Protobuf template, preserving unrelated fields."""
import struct


def varint(value):
    data = bytearray()
    while value > 127:
        data.append((value & 127) | 128)
        value >>= 7
    data.append(value)
    return bytes(data)


def read_varint(data, offset):
    value = 0
    for shift in range(0, 70, 7):
        if offset >= len(data):
            break
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, offset
    raise ValueError("Invalid template varint")


def fields(data):
    offset = 0
    while offset < len(data):
        start = offset
        tag, offset = read_varint(data, offset)
        number, wire = divmod(tag, 8)
        if wire == 0:
            value, offset = read_varint(data, offset)
        elif wire in (1, 2, 5):
            if wire == 2:
                size, offset = read_varint(data, offset)
            else:
                size = 8 if wire == 1 else 4
            end = offset + size
            if end > len(data):
                raise ValueError("Truncated template field")
            value, offset = data[offset:end], end
        else:
            raise ValueError("Unsupported template wire type")
        yield number, wire, value, data[start:offset]


def field(number, wire, value):
    prefix = varint(number * 8 + wire)
    if wire == 0:
        return prefix + varint(value)
    if wire == 2:
        prefix += varint(len(value))
    return prefix + value


def value(data, number, wire, default=None):
    matches = [item for n, w, item, _ in fields(data) if n == number and w == wire]
    if len(matches) > 1:
        raise ValueError("Unexpected repeated template field")
    return matches[0] if matches else default


def replace(data, edits):
    edits = dict(edits)
    out = []
    for number, wire, _, original in fields(data):
        key = number, wire
        if key in edits:
            replacement = edits.pop(key)
            if replacement is not None:
                out.append(field(number, wire, replacement))
        else:
            out.append(original)
    for (number, wire), replacement in edits.items():
        if replacement is not None:
            out.append(field(number, wire, replacement))
    return b"".join(out)


def nested(data, number, change):
    original = value(data, number, 2)
    if original is None:
        raise ValueError("Missing template submessage")
    return replace(data, {(number, 2): change(original)})


def layout(header, snapshot, commands, matrices, file_source, width, height):
    def bounds(data):
        return replace(data, {(1, 5): None, (2, 5): None,
                              (3, 5): struct.pack("<f", width), (4, 5): struct.pack("<f", height)})

    def position(data):
        # Matrix fields 4 and 7 are the x and y translation. Keep the timestamp.
        identity = struct.pack("<f", 1)
        return replace(data, {(2, 5): identity, (3, 5): None, (4, 5): None,
                              (5, 5): None, (6, 5): identity, (7, 5): None,
                              (8, 5): None, (9, 5): None, (10, 5): identity})

    def picture(data):
        if value(data, 2, 0) != 2:
            raise ValueError("Template does not contain the expected image graph")
        return nested(nested(data, 3, bounds), 4, position)

    header = replace(header, {(2, 0): width, (3, 0): height})
    snapshot = nested(snapshot, 2, lambda graph: nested(graph, 5, picture))
    file_source = nested(file_source, 1, lambda info: replace(info, {(2, 0): width, (3, 0): height}))
    matrices = nested(matrices, 1, lambda source: nested(source, 1, position))

    out = []
    amended = set()
    for number, wire, data, original in fields(commands):
        if (number, wire) != (1, 2):
            out.append(original)
            continue
        kind = value(data, 4, 0)
        payload = value(data, 5, 2, b"")
        if kind == 1 and value(payload, 1, 0) == 2:
            data = nested(data, 5, lambda graph: nested(graph, 3, bounds))
            amended.add("image_add")
        elif kind == 3:
            def graph_matrix(graph):
                graph = nested(graph, 1, lambda item: nested(item, 3, bounds))
                for key in (2, 3):
                    if value(graph, key, 2) is not None:
                        graph = nested(graph, key, position)
                return graph
            data = nested(data, 5, graph_matrix)
            amended.add("image_matrix")
        out.append(field(1, 2, data))
    if amended != {"image_add", "image_matrix"}:
        raise ValueError("Template image commands do not match the expected layout")
    return header, snapshot, b"".join(out), matrices, file_source
