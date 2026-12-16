# RS-485 wiring notes

- **A/B polarity naming is not consistent between vendors.** Some makers label the
  non-inverting line "A" and others "B" (or use D+/D-, +/-, TX+/TX-). If nothing
  communicates, swap the two signal wires before suspecting the protocol. Check each
  device manual for which pin is the inverting line.
- **Two signal wires plus a reference.** Use a twisted pair for the data lines.
- **120 ohm termination at both ends of the bus only** (the two physical ends), not at
  every device. Many USB-RS485 adapters and devices have a switch or jumper for this.
- **Biasing (fail-safe) resistors** keep the bus in a defined idle state when no one is
  driving it. Often built into the adapter or one device; add only once on the bus.
  Too many bias networks in parallel can overload the drivers.
- **Shared ground / reference.** Connect the signal ground (common) between nodes, or
  use isolated adapters, so the common-mode voltage stays within the receivers' range.
  Follow the device manual for shield grounding (usually grounded at one end).
- **Topology:** daisy chain, short stubs. Avoid stars.
- **Half duplex:** only one node transmits at a time. The gateway is the only master;
  devices answer only when polled. Direction switching is automatic on most USB-RS485
  adapters; use `direction_control: rts` only for UARTs that need manual control.
- **Settings must match on every node:** 9600 baud, 8 data bits, no parity, 1 stop bit.
- Keep RS-485 away from high-power cables; use shielded twisted pair in noisy areas.
