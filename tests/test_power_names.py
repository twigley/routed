"""Supply / ground net-name test shared by the router (track width) and the quality report."""
import pytest

from copperway.router.quality import _power

SUPPLY = ["GND", "AGND", "VSS", "GNDA", "VCC", "VDD", "VCC_IO", "VDDA", "VBUS", "+5V", "+3V3", "+3.3V", "+1V8", "+12V",
          "-5V", "+VBATT", "PWR3V3", "PWR1V1", "PWR5V0", "PWR1V8", "3V3", "1V8", "5V", "12V", "3.3V", "5V_SYS",
          "3V3_LDO", "1V8_CAM", "VIN", "VBAT", "VSYS", "VMOT", "USB_VBUS", "BULK_VIN", "ADC_AVDD", "MOTOR_PWR",
          "PS_1V8", "V3V3", "CAM_2V8"]
SIGNAL = ["3V3_EN", "5V_EN", "1V8_PG", "1V0_FB", "12V_SNS", "3V3_SEN_+", "VBUS_SENSE", "VBUS_EN", "VCC_FB", "VREF",
          "ADC_VREF", "DRAM_VREF", "VREF_DDR1", "ADC_VBAT", "VBAT_SENSE", "PWR_EN", "PWR_GOOD", "PWR_BTN", "PWRGD",
          "SDA_3V3", "SCL_1V8", "I2C_SDA_3V3", "PG_3V3", "EN_1V8", "SENSE_3V3", "VSYNC_CAM0_3V3", "M1_VSYNC_1V8",
          "13MHz_1V8", "LED_5V_EN", "USB_D+", "SPI_CLK", "NRST", "VSENSE", "~{3V3_EN}", "unconnected-(U1-VBUS-Pad40)",
          "Net-(U1-VCC)", "CAM_RST_1V8", "30V_GATE", "12V_ILIM", "GPIO4_1V8", "USB_UART_3V3", "I2C_CONN_3V3"]


@pytest.mark.parametrize("prefix", ["", "/", "/power/", "/sheet/sub/"])
@pytest.mark.parametrize("name", SUPPLY)
def test_supply(prefix, name):
    assert _power(prefix + name), prefix + name


@pytest.mark.parametrize("prefix", ["", "/", "/power/"])
@pytest.mark.parametrize("name", SIGNAL)
def test_signal(prefix, name):
    assert not _power(prefix + name), prefix + name


def test_is_power_review_cases():
    from copperway.constraints.infer import is_power
    for n in ["+VBATT", "+HV", "+5V", "VIN", "3V3", "PWR3V3", "USB_VBUS"]:
        assert is_power(n), n
    for n in ["+IN", "+OUT", "3V3_SW", "5V_SW", "VINP", "VIN_N", "IRQ_3V3", "TX_3V3", "SPI_3V3"]:  # signals / switch nodes
        assert not is_power(n), n
