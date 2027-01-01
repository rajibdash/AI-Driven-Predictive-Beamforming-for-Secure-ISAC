# Author: Rajib Dash
"""Messages inside the base station (M1.10). Expected octets are written out from the format."""
import copy
import dataclasses
import zlib

import numpy as np
import pytest

from secure_isac.config import load_experiment
from secure_isac.radio import codebook
from secure_isac.records import RecordError
from secure_isac.signalling import internal, slot_command
from secure_isac.signalling.bits import Message, MessageError
from secure_isac.signalling.internal import CHANNELS, NONE, decode, encode

from .. import examples


@pytest.fixture(scope="module")
def radio(configs):
    return load_experiment(configs / "experiment" / "h1_prediction.yaml").radio


@pytest.fixture(scope="module")
def carrier(radio):
    return radio.carrier


def allocation(channel="PDSCH", **values):
    """Data on beam 24 in symbols 2 to 13 of 264 resource blocks."""
    return {"channel": CHANNELS.index(channel), "device": 0x4601, "wide": 0, "beam": 24,
            "first_symbol": 2, "symbols": 12, "first_block": 0, "blocks": 264, "mcs": 17,
            "harq_process": 3, "redundancy": 0, "payload": NONE, **values}


def command(*allocations, payloads=1):
    return {"allocations": list(allocations),
            "payloads": [{"content": Message(b"\xab\xc0", 10)} for _ in range(payloads)]}


def with_checksum(data):
    return data + zlib.crc32(data).to_bytes(4)


# Format ---------------------------------------------------------------------------------

def test_octets_of_a_message():
    """Header, number of entries, one bearer, and CRC-32 of IEEE 802.3."""
    content = {"bearers": [{"device": 0x4601, "bearer": 4, "octets": 70_000, "oldest_ms": 12}]}
    data = encode("BufferStatus", slot=321, content=content, sequence=5)
    expected = bytes.fromhex("5349 01 01 00000005 00000141 0000000b 0001 4601 04 00011170 000c")
    assert data == with_checksum(expected)
    assert decode(data) == ("BufferStatus", 5, 321, content)


def test_octets_of_numbers_with_a_sign_or_fraction():
    content = {"update": 1, "detections": [
        {"target": 1, "slot": 640, "azimuth_deg": -1.5, "range_m": 100.0,
         "radial_speed_mps": -33.25, "echo_sinr_db": 30.0}]}
    data = encode("SensingResult", 640, content)
    # Sign, 8 bits of exponent, and 23 bits of fraction (IEEE 754)
    assert data[16:-4] == bytes.fromhex(
        "00000001 0001 01 00000280 bfc00000 42c80000 c2050000 41f00000")
    assert decode(data).content == content


def test_payload_has_a_length_in_bits():
    data = encode("SlotCommand", 0, command(payloads=1))
    assert data[16:-4] == bytes.fromhex("0000 0001 0000000a abc0")
    wrong = bytearray(data[:-4])
    wrong[-1] |= 1  # behind the last bit
    with pytest.raises(MessageError):
        decode(with_checksum(bytes(wrong)))


def test_crc_known_value():
    """Check value of CRC-32: the digits 1 to 9 give CBF43926."""
    assert zlib.crc32(b"123456789") == 0xCBF43926


def test_each_message_names_its_signal():
    signals = {signal for signal, _ in internal.MESSAGES.values()}
    assert signals == {"I5", "I6", "S20", "S9", "S10", "S11", "I11", "S16",
                       "S8", "S12", "S13", "S14", "S23", "S25", "I15"}
    assert len(internal.NAMES) == 24


def test_every_damaged_bit_is_found():
    data = encode("SlotTick", 7, {"frame": 1023, "slot_in_frame": 79})
    for bit in range(8 * len(data)):
        wrong = bytearray(data)
        wrong[bit // 8] ^= 1 << bit % 8
        with pytest.raises(MessageError):
            decode(bytes(wrong))


@pytest.mark.parametrize("change", [
    lambda d: d[:-5], lambda d: d + b"\0", lambda d: b"", lambda d: b"\0" + d[1:],
    lambda d: d[:2] + b"\2" + d[3:], lambda d: d[:3] + b"\0" + d[4:],
    lambda d: d[:3] + b"\x19" + d[4:],     # type 25 does not exist
    lambda d: d[:12] + b"\xff" * 4 + d[16:],
    lambda d: d[:-1] + b"\x50",            # slot 80 of a frame
    lambda d: d[:-3] + b"\x04\0\0"])       # frame 1024
def test_wrong_message_with_a_right_checksum(change):
    data = encode("SlotTick", 7, {"frame": 5, "slot_in_frame": 79})[:-4]
    with pytest.raises(MessageError):
        decode(with_checksum(change(data)))


@pytest.mark.parametrize("values", [
    {"frame": 1024}, {"frame": -1}, {"frame": 1.0}, {"frame": True}, {"frame": None},
    {"other": 1}])
def test_wrong_value_is_not_sent(values):
    with pytest.raises(MessageError):
        encode("SlotTick", 0, {"frame": 0, "slot_in_frame": 0, **values})


def test_wrong_header_values():
    content = {"frame": 0, "slot_in_frame": 0}
    for name, slot, sequence in (("Other", 0, 0), ("SlotTick", -1, 0), ("SlotTick", 1 << 32, 0),
                                 ("SlotTick", 0, 1 << 32), ("SlotTick", 0.0, 0)):
        with pytest.raises(MessageError):
            encode(name, slot, content, sequence)


def test_cpp_table_is_current(root):
    assert (root / internal.TABLE).read_text("utf-8") == internal.write_table()


# Rules of a slot command ----------------------------------------------------------------

def test_allowed_slots(carrier):
    """DDDSU: slot 3 has 10 downlink, 2 guard, and 2 uplink symbols."""
    assert (carrier.special_downlink, carrier.special_guard, carrier.special_uplink) == (10, 2, 2)
    control = allocation("PDCCH", first_symbol=0, symbols=2, payload=0)
    data = allocation(payload=1)
    assert slot_command.check_slot(carrier, 0, command(control, data, payloads=2)) == 0
    short = allocation(symbols=8, payload=0)
    sounding = allocation("SRS", first_symbol=12, symbols=2, beam=3)
    assert slot_command.check_slot(carrier, 3, command(short, sounding)) == 0
    assert slot_command.check_slot(carrier, 4, command(allocation("PUSCH"), payloads=0)) == 0
    assert slot_command.check_slot(carrier, 0, command(payloads=0)) == 0


@pytest.mark.parametrize("slot, allocations, payloads, result", [
    (0, [{"first_symbol": 3}], 1, "OUTSIDE"),
    (0, [{"first_block": 1}], 1, "OUTSIDE"),
    (0, [{"wide": 1, "beam": 8}], 1, "OUTSIDE"),
    (3, [{"symbols": 9}], 1, "DIRECTION"),
    (4, [{}], 1, "DIRECTION"),
    (0, [{"channel": "PUSCH", "payload": NONE}], 0, "DIRECTION"),
    (3, [{"channel": "SRS", "payload": NONE, "first_symbol": 11, "symbols": 2}], 0,
     "DIRECTION"),
    (0, [{"blocks": 10}, {"first_block": 10, "blocks": 10, "beam": 25}], 1, "BEAMS"),
    (0, [{"blocks": 10, "beam": 1}, {"first_block": 10, "blocks": 10, "beam": 1, "wide": 1}], 1,
     "BEAMS"),
    (0, [{"blocks": 65}, {"first_block": 64, "blocks": 10}], 1, "OVERLAP"),
    (0, [{"payload": NONE}], 0, "PAYLOAD"),
    (0, [{"payload": 1}], 1, "PAYLOAD"),
    (0, [{"channel": "CSI-RS"}], 1, "PAYLOAD"),
    (0, [{}], 2, "PAYLOAD")])
def test_refused_slots(carrier, slot, allocations, payloads, result):
    parts = [allocation(**{"payload": 0, **a}) for a in allocations]
    found = slot_command.check_slot(carrier, slot, command(*parts, payloads=payloads))
    assert found == getattr(slot_command, result)


def test_two_users_share_a_beam(carrier):
    parts = (allocation(blocks=64, payload=0), allocation(first_block=64, blocks=200, payload=0))
    assert slot_command.check_slot(carrier, 0, command(*parts)) == slot_command.OK


def test_beam_control_has_one_section_per_beam():
    """The switch from beam 23 to 24 is a new section. An empty symbol ends one as well."""
    parts = (allocation("PDCCH", first_symbol=0, symbols=2, beam=23),
             allocation(first_symbol=2, symbols=5), allocation("CSI-RS", first_symbol=7, symbols=1),
             allocation("CSI-RS", first_symbol=9, symbols=1),
             allocation("SSB", first_symbol=10, symbols=4, wide=1, beam=3))
    sections = slot_command.beam_control(command(*parts))["sections"]
    assert [(s["first_symbol"], s["symbols"], s["wide"], s["beam"]) for s in sections] == [
        (0, 2, 0, 23), (2, 6, 0, 24), (9, 1, 0, 24), (10, 4, 1, 3)]
    assert decode(encode("BeamControl", 9, {"sections": sections})).content["sections"] == sections


# Radio and echo data --------------------------------------------------------------------

def test_weights_of_a_beam_give_its_pattern(radio):
    """S10: the received weights form the same beam as the beam ID of S9, in any direction."""
    array, rng = radio.array, np.random.default_rng(2)
    u_h, u_v = rng.uniform(-1, 1, (2, 50))
    waves = np.array([codebook.steering(array, h, v) for h, v in zip(u_h, u_v, strict=True)])
    expected = codebook.beam_gain(array, u_h, u_v)
    for beam in (0, 24, 63):
        section = {"first_symbol": 0, "symbols": 14, "first_block": 0, "blocks": 264,
                   "uplink": 0,
                   **slot_command.pack_weights(codebook.beam_weights(array, beam))}
        message = encode("BeamWeights", 9, {"sections": [section]})
        weights = slot_command.unpack_weights(decode(message).content["sections"][0])
        gain = np.abs(waves @ weights.conj())**2 / 64
        assert gain == pytest.approx(expected[:, beam], abs=1e-3)


def test_wrong_weights(radio):
    weights = codebook.beam_weights(radio.array, 24)
    for wrong in (weights[:63], weights * 9, weights * np.nan):
        with pytest.raises(MessageError):
            slot_command.pack_weights(wrong)


def test_echo_samples_by_hand():
    """Largest part 0.75 = 24576 · 2^-15. The other parts use the same exponent."""
    exponent, data = slot_command.pack_samples([0.75 - 0.5j, 0.25j])
    assert (exponent, data.hex()) == (-15, "6000c00000002000")
    assert slot_command.unpack_samples(exponent, data).tolist() == [0.75 - 0.5j, 0.25j]
    assert slot_command.pack_samples([0j]) == (0, bytes(4))


def test_echo_rounding_error():
    """At most half a step, which is 2^-15 of the largest part or less: 90 dB below it."""
    rng = np.random.default_rng(1)
    for level in (1e-9, 1.0, 1e9):
        samples = (rng.normal(size=(3168, 2)) @ [1, 1j] * level).astype(np.complex64)
        received = slot_command.unpack_samples(*slot_command.pack_samples(samples))
        largest = max(np.abs(samples.real).max(), np.abs(samples.imag).max())
        error = received - samples
        assert max(np.abs(error.real).max(), np.abs(error.imag).max()) <= largest * 2**-15


def test_echo_largest_part_is_rounded_up():
    """32767.9 would become 32768, which 16 bits cannot hold."""
    exponent, data = slot_command.pack_samples([32767.9])
    assert (exponent, int.from_bytes(data[:2])) == (1, 16384)


def test_echo_update_has_the_documented_size():
    """docs/signalling.md: 91 Mbit for 56 symbols of 16 channels with 3168 subcarriers."""
    _, samples = slot_command.pack_samples(np.ones(3168))
    data = encode("EchoSamples", 0, {"update": 1, "group": 13, "symbol": 5, "beam": 24,
                                     "channel": 15, "first_subcarrier": 0, "exponent": -14,
                                     "samples": samples})
    assert 56 * 16 * 8 * len(samples) / 1e6 == pytest.approx(91, abs=0.5)
    assert len(data) / len(samples) < 1.005


def test_wrong_samples():
    for samples in ([], [np.nan], [np.inf], [3e38]):
        with pytest.raises(MessageError):
            slot_command.pack_samples(samples)
    for exponent, content in ((0, b"123"), (113, bytes(4)), (-127, bytes(4))):
        with pytest.raises(MessageError):
            slot_command.unpack_samples(exponent, content)


# Records --------------------------------------------------------------------------------

def unusable():
    mean = np.full(64, -90.0)
    mean[[3, 4, 5]] = np.nan, np.inf, -np.inf
    return mean


@pytest.mark.parametrize("record", [
    examples.observation(), examples.observation(period_slots=160),
    examples.observation(sensing_state=np.zeros((2, 4)), sensing_var=np.zeros((2, 4)),
                         sensing_valid=[False, False],
                         sensing_reason=("SENSING_OLD", "TARGET_MISMATCH")),
    examples.forecast(), examples.forecast(mean_dbm=unusable()),
    examples.decision(top1_prob=1 / 3),
    examples.decision(policy="P3", allowed=np.arange(64) % 3 == 0, shortlist=[24, 27, -1, -1],
                      active_beams=[24, -1, -1, -1, -1, -1, -1, -1], blockage_warning_slot=900)])
def test_records_arrive_without_a_loss(record):
    """Also an unusable forecast: the policy must see it to answer with INVALID."""
    name, content = slot_command.record_content(record)
    received = decode(encode(name, 10_240, content))
    assert slot_command.read_record(received) == record


def test_received_record_is_checked_again():
    """All values are in their range, but the decision contradicts itself."""
    name, content = slot_command.record_content(examples.decision())
    content = copy.deepcopy(content) | {"apply_slot": 10_240}
    with pytest.raises(RecordError):
        slot_command.read_record(decode(encode(name, 0, content)))
    with pytest.raises(MessageError):
        slot_command.record_content(examples.evaluation())  # contains the truth
    with pytest.raises(MessageError):
        slot_command.read_record(decode(encode("SlotTick", 0, {"frame": 0, "slot_in_frame": 0})))


def test_message_holds_every_field_of_a_record():
    for record in (examples.observation(), examples.forecast(), examples.decision()):
        name, content = slot_command.record_content(record)
        fields = {f.name for f in dataclasses.fields(record)}
        if name == "Observation":
            fields = fields - {"rsrp_dbm", "rsrp_mask", "rsrp_slot"} | {"history"}
        assert content.keys() == fields == {f.name for f in internal.MESSAGES[name][1]}
