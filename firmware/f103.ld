ENTRY(Reset_Handler)
MEMORY {
  FLASH (rx) : ORIGIN = __flash_start, LENGTH = 0x08010000 - __flash_start
  RAM (rwx) : ORIGIN = 0x20000020, LENGTH = 20K - 32
}
SECTIONS {
 .vectors : { KEEP(*(.vectors)) } > FLASH
 .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
 .data : { _data = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT> FLASH
 _load = LOADADDR(.data);
 .bss (NOLOAD) : { _bss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
 ASSERT(_ebss <= 0x20004C00, "Stack space exhausted")
}
