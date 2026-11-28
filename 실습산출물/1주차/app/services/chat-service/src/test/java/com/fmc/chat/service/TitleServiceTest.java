package com.fmc.chat.service;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

/** 제목 정리 규칙 단위 테스트(모델 출력 → 20자 이내 한 줄). */
class TitleServiceTest {

	@Test
	@DisplayName("따옴표·마침표·'제목:' 접두어 제거, 첫 줄만")
	void cleansModelOutput() {
		assertThat(TitleService.clean("\"린넨 셔츠 추천\"", 20)).isEqualTo("린넨 셔츠 추천");
		assertThat(TitleService.clean("제목: 반품 기한 문의.\n설명은 생략", 20)).isEqualTo("반품 기한 문의");
		assertThat(TitleService.clean("  「여름 프로모션 문구」  ", 20)).isEqualTo("여름 프로모션 문구");
	}

	@Test
	@DisplayName("20자(코드 포인트)를 넘으면 자른다")
	void truncatesToMaxChars() {
		String cleaned = TitleService.clean("가나다라마바사아자차카타파하가나다라마바사아자", 20);
		assertThat(cleaned.codePointCount(0, cleaned.length())).isEqualTo(20);
	}

	@Test
	@DisplayName("null·공백은 빈 문자열(저장하지 않음)")
	void blank() {
		assertThat(TitleService.clean(null, 20)).isEmpty();
		assertThat(TitleService.clean("   \n ", 20)).isEmpty();
	}
}
