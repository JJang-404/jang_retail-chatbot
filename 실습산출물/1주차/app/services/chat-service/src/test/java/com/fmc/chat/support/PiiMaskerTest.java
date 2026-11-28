package com.fmc.chat.support;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/**
 * PII 마스킹 단위 테스트 (FMC FC-03). 출처(J-6): 리테일 PiiMaskerTest 복사 후
 * 대표번호 구분자('-'만)·주민등록번호·FMC 질문 오탐 사례를 추가.
 */
class PiiMaskerTest {

	@ParameterizedTest(name = "전화번호 [{0}] 마스킹")
	@ValueSource(strings = { "010-1234-5678", "01012345678", "010 1234 5678", "010.1234.5678", "011-123-4567",
			"+82-10-1234-5678", "+82 10 1234 5678", "02-123-4567", "02-1234-5678", "031-123-4567", "064 712 3456",
			"1588-1234", "1644-5678" })
	void masksPhoneNumbers(String phone) {
		String masked = PiiMasker.mask("연락처는 " + phone + " 입니다");
		assertThat(masked).isEqualTo("연락처는 [PHONE] 입니다");
		assertThat(PiiMasker.containsPii(masked)).isFalse();
	}

	@Test
	@DisplayName("문장 끝 마침표 앞 전화번호도 가린다")
	void masksPhoneBeforePeriod() {
		assertThat(PiiMasker.mask("담당자 010-1234-5678.")).isEqualTo("담당자 [PHONE].");
	}

	@ParameterizedTest(name = "이메일 [{0}] 마스킹")
	@ValueSource(strings = { "user@example.com", "a.b+tag@fab.co.kr", "first_last-01@mail.example.org",
			"USER123@EXAMPLE.NET" })
	void masksEmails(String email) {
		String masked = PiiMasker.mask("메일 " + email + "로 보내 주세요");
		assertThat(masked).isEqualTo("메일 [EMAIL]로 보내 주세요");
		assertThat(PiiMasker.containsPii(masked)).isFalse();
	}

	@Test
	@DisplayName("주민등록번호를 가린다(FMC 추가)")
	void masksResidentRegistrationNumber() {
		String masked = PiiMasker.mask("작업자 900101-1234567 계정");
		assertThat(masked).isEqualTo("작업자 [RRN] 계정");
		assertThat(PiiMasker.containsPii(masked)).isFalse();
	}

	@Test
	@DisplayName("한 문장에 여러 개가 섞여도 모두 가린다")
	void masksMultipleOccurrences() {
		String text = "010-1111-2222 또는 kim@test.com, 비상시 02-333-4444 / lee@test.co.kr";
		assertThat(PiiMasker.mask(text)).isEqualTo("[PHONE] 또는 [EMAIL], 비상시 [PHONE] / [EMAIL]");
	}

	@ParameterizedTest(name = "개인정보가 아닌 [{0}]는 그대로")
	@ValueSource(strings = { "EQP-03 데이터가 안 들어와요", "S6F11 메시지가 뭐야", "RF 전력 1500.1234 W 가 정상이야?",
			"챔버 압력 1588 1234 mTorr", "2026-11-27 14:05:00 이후 heartbeat 없음", "LOT-20261127-0001 추적",
			"192.168.10.21 수집기 PC", "trace 1,000건 조회", "E5-S6F11#c2 근거" })
	void keepsNonPii(String text) {
		assertThat(PiiMasker.mask(text)).isEqualTo(text);
	}

	@Test
	@DisplayName("null·빈 문자열은 그대로")
	void nullAndEmpty() {
		assertThat(PiiMasker.mask(null)).isNull();
		assertThat(PiiMasker.mask("")).isEmpty();
	}
}
