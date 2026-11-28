"""FMC 설비 데이터 계약(v0.2)과 가상 설비 데이터 시뮬레이터."""

# 패키지(생성기) 버전은 0.1.0으로 둔다 — fmc-fdc-lab이 fmc-simulator==0.1.0으로 고정해 두어서, 올리면 그쪽 잠금이 깨진다.
# 계약 버전은 생성기 버전과 따로 간다(contract/schema.yaml의 x-contract-version).
__version__ = "0.1.0"
CONTRACT_VERSION = "0.2"
