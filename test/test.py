"""The short set that the Tiny Tapeout workflows run, on the RTL and on the final gates. test/run.sh runs everything."""
from test_eth import rewrite, tail                       # noqa: F401
from test_host import host, reload                       # noqa: F401
from test_proto import i2c_target, spi_modes, uart       # noqa: F401
