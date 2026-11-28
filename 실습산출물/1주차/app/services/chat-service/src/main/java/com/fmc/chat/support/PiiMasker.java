package com.fmc.chat.support;

import java.util.regex.Pattern;

/**
 * 메시지 본문의 개인정보 패턴을 저장·하위 전달 전에 가린다 (FMC FC-03 "PII 마스킹").
 *
 * <p>출처(J-6): 리테일 {@code com.retail.chat.support.PiiMasker} 복사 후 FMC 로 수정.
 *
 * <p>대상 패턴
 * <ul>
 *   <li>이메일: {@code 아이디@도메인.최상위} → {@value #EMAIL_MASK}</li>
 *   <li>주민등록번호: 생년월일 6자리-성별 1~4 + 6자리 → {@value #RRN_MASK} (FMC 추가)</li>
 *   <li>휴대전화: 010·011·016·017·018·019 + 3~4자리 + 4자리 (구분자 '-'·'.'·공백·없음), 국가번호 {@code +82 10-…} 포함</li>
 *   <li>지역번호 일반전화: 02·031~064 + 3~4자리 + 4자리</li>
 *   <li>대표번호: 15xx·16xx·18xx-xxxx — <b>구분자 '-' 일 때만</b>(FMC 수정). 리테일은 '.'·공백도 잡았으나
 *       FMC 질문에는 {@code 1500.1234} 같은 센서 값(소수)이 나와 오탐이 된다.</li>
 * </ul>
 * 숫자 앞뒤가 다른 숫자에 붙어 있으면(설비 ID·시각·로트 번호 등 더 긴 숫자열) 가리지 않는다.
 */
public final class PiiMasker {

	public static final String EMAIL_MASK = "[EMAIL]";
	public static final String PHONE_MASK = "[PHONE]";
	public static final String RRN_MASK = "[RRN]";

	private static final Pattern EMAIL = Pattern.compile(
			"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}");

	// 주민등록번호: YYMMDD-[1-4]NNNNNN. 앞뒤가 숫자면 제외.
	private static final Pattern RRN = Pattern.compile(
			"(?<!\\d)\\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\\d|3[01])-[1-4]\\d{6}(?!\\d)");

	// (?<!\d) / (?!\d): 더 긴 숫자열의 일부는 제외. 구분자는 '-', '.', 공백 하나 또는 없음.
	private static final Pattern PHONE = Pattern.compile(
			"(?<![\\d+])(?:"
					+ "(?:\\+82[-.\\s]?|0)1[016789][-.\\s]?\\d{3,4}[-.\\s]?\\d{4}"   // 휴대전화(+82 10 … 포함)
					+ "|0(?:2|[3-6][1-5])[-.\\s]?\\d{3,4}[-.\\s]?\\d{4}"              // 지역번호 일반전화
					+ "|1[568]\\d{2}-\\d{4}"                                          // 대표번호('-'만)
					+ ")(?!\\d)");

	private PiiMasker() {
	}

	/** 개인정보 패턴을 마스킹한 문자열을 돌려준다. null 은 그대로 null. */
	public static String mask(String text) {
		if (text == null || text.isEmpty()) {
			return text;
		}
		// 이메일 → 주민등록번호 → 전화 순(앞의 패턴 안 숫자가 전화번호로 오인되지 않게).
		String masked = EMAIL.matcher(text).replaceAll(EMAIL_MASK);
		masked = RRN.matcher(masked).replaceAll(RRN_MASK);
		return PHONE.matcher(masked).replaceAll(PHONE_MASK);
	}

	/** 검증용: 마스킹되지 않은 개인정보 패턴이 남아 있는지. */
	public static boolean containsPii(String text) {
		return text != null
				&& (EMAIL.matcher(text).find() || RRN.matcher(text).find() || PHONE.matcher(text).find());
	}
}
