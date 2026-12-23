import os
import xml.etree.ElementTree as ET

JMX_DIR = r"F:\Development_Project\seckill-cache-benchmark\jmeter"
os.makedirs(JMX_DIR, exist_ok=True)


def write_file(name: str, content: str):
    path = os.path.join(JMX_DIR, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    print(f"Generated {path}")


def http_get_plan(
    test_name: str,
    path: str,
    query_params: list[tuple[str, str]],
    default_threads: int = 100,
    default_rampup: int = 5,
    default_duration: int = 20,
    default_loops: int = -1,
    csv_var: str | None = None,
    sync_timer_users: int = 0,
    expect_code_zero: bool = True,
):
    scheduler = "true" if default_duration > 0 else "false"
    loop_count = "-1" if default_duration > 0 else str(default_loops)
    continue_forever = "true" if default_duration > 0 else "false"

    args_xml = ""
    for k, v in query_params:
        args_xml += f"""
              <elementProp name="{k}" elementType="HTTPArgument">
                <boolProp name="HTTPArgument.always_encode">false</boolProp>
                <stringProp name="Argument.value">{v}</stringProp>
                <stringProp name="Argument.metadata">=</stringProp>
                <boolProp name="HTTPArgument.use_equals">true</boolProp>
                <stringProp name="Argument.name">{k}</stringProp>
              </elementProp>"""

    csv_xml = ""
    if csv_var:
        csv_xml = f"""
        <CSVDataSet guiclass="TestBeanGUI" testclass="CSVDataSet" testname="CSV Data Set" enabled="true">
          <stringProp name="delimiter">,</stringProp>
          <stringProp name="fileEncoding">UTF-8</stringProp>
          <stringProp name="filename">${{__P(csvFile,data.csv)}}</stringProp>
          <boolProp name="ignoreFirstLine">false</boolProp>
          <boolProp name="quotedData">false</boolProp>
          <boolProp name="recycle">true</boolProp>
          <stringProp name="shareMode">shareMode.all</stringProp>
          <boolProp name="stopThread">false</boolProp>
          <stringProp name="variableNames">{csv_var}</stringProp>
        </CSVDataSet>
        <hashTree/>"""

    sync_xml = ""
    if sync_timer_users > 0:
        sync_xml = f"""
        <SyncTimer guiclass="TestBeanGUI" testclass="SyncTimer" testname="Synchronizing Timer" enabled="true">
          <stringProp name="groupSize">${{__P(threads,{sync_timer_users})}}</stringProp>
          <longProp name="timeoutInMs">10000</longProp>
        </SyncTimer>
        <hashTree/>"""

    assert_pattern = '&quot;code&quot;:&quot;0&quot;' if expect_code_zero else '&quot;code&quot;:'

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">
  <hashTree>
    <TestPlan guiclass="TestPlanGui" testclass="TestPlan" testname="{test_name}" enabled="true">
      <boolProp name="TestPlan.functional_mode">false</boolProp>
      <boolProp name="TestPlan.tearDown_on_shutdown">true</boolProp>
      <boolProp name="TestPlan.serialize_threadgroups">false</boolProp>
      <elementProp name="TestPlan.user_defined_variables" elementType="Arguments"/>
    </TestPlan>
    <hashTree>
      <ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" testname="{test_name} ThreadGroup" enabled="true">
        <stringProp name="ThreadGroup.on_sample_error">continue</stringProp>
        <elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController" testname="Loop Controller" enabled="true">
          <boolProp name="LoopController.continue_forever">{continue_forever}</boolProp>
          <stringProp name="LoopController.loops">${{__P(loops,{loop_count})}}</stringProp>
        </elementProp>
        <stringProp name="ThreadGroup.num_threads">${{__P(threads,{default_threads})}}</stringProp>
        <stringProp name="ThreadGroup.ramp_time">${{__P(rampup,{default_rampup})}}</stringProp>
        <boolProp name="ThreadGroup.scheduler">{scheduler}</boolProp>
        <stringProp name="ThreadGroup.duration">${{__P(duration,{default_duration})}}</stringProp>
        <stringProp name="ThreadGroup.delay">0</stringProp>
        <boolProp name="ThreadGroup.same_user_on_next_iteration">true</boolProp>
      </ThreadGroup>
      <hashTree>{csv_xml}{sync_xml}
        <HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy" testname="{test_name}" enabled="true">
          <elementProp name="HTTPsampler.Arguments" elementType="Arguments" guiclass="HTTPArgumentsPanel" testclass="Arguments" enabled="true">
            <collectionProp name="Arguments.arguments">{args_xml}
            </collectionProp>
          </elementProp>
          <stringProp name="HTTPSampler.domain">${{__P(host,127.0.0.1)}}</stringProp>
          <stringProp name="HTTPSampler.port">${{__P(port,10020)}}</stringProp>
          <stringProp name="HTTPSampler.protocol">http</stringProp>
          <stringProp name="HTTPSampler.path">{path}</stringProp>
          <stringProp name="HTTPSampler.method">GET</stringProp>
          <boolProp name="HTTPSampler.follow_redirects">true</boolProp>
          <boolProp name="HTTPSampler.auto_redirects">false</boolProp>
          <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
          <boolProp name="HTTPSampler.DO_MULTIPART_POST">false</boolProp>
          <stringProp name="HTTPSampler.connect_timeout">5000</stringProp>
          <stringProp name="HTTPSampler.response_timeout">10000</stringProp>
        </HTTPSamplerProxy>
        <hashTree>
          <ResponseAssertion guiclass="AssertionGui" testclass="ResponseAssertion" testname="JSON Code Assertion" enabled="true">
            <collectionProp name="Asserion.test_strings">
              <stringProp name="1">{assert_pattern}</stringProp>
            </collectionProp>
            <stringProp name="Assertion.test_field">Assertion.response_data</stringProp>
            <boolProp name="Assertion.assume_success">false</boolProp>
            <intProp name="Assertion.test_type">16</intProp>
          </ResponseAssertion>
          <hashTree/>
        </hashTree>
      </hashTree>
    </hashTree>
  </hashTree>
</jmeterTestPlan>
"""


def http_post_redeem_plan(
    test_name: str,
    path: str,
    default_threads: int = 100,
    default_rampup: int = 2,
    default_duration: int = 20,
    default_loops: int = -1,
    use_csv_user: bool = True,
    fixed_user_id: str = "1990000000000000001",
    sync_timer_users: int = 0,
    expect_code_zero: bool = True,
    stop_on_eof: bool = False,
):
    scheduler = "true" if default_duration > 0 else "false"
    loop_count = "-1" if default_duration > 0 else str(default_loops)
    continue_forever = "true" if default_duration > 0 else "false"

    user_header_val = "${userId}" if use_csv_user else fixed_user_id

    csv_xml = ""
    if use_csv_user:
        recycle = "false" if stop_on_eof else "true"
        stop_thread = "true" if stop_on_eof else "false"
        csv_xml = f"""
        <CSVDataSet guiclass="TestBeanGUI" testclass="CSVDataSet" testname="Users CSV" enabled="true">
          <stringProp name="delimiter">,</stringProp>
          <stringProp name="fileEncoding">UTF-8</stringProp>
          <stringProp name="filename">${{__P(csvFile,users.csv)}}</stringProp>
          <boolProp name="ignoreFirstLine">false</boolProp>
          <boolProp name="quotedData">false</boolProp>
          <boolProp name="recycle">{recycle}</boolProp>
          <stringProp name="shareMode">shareMode.all</stringProp>
          <boolProp name="stopThread">{stop_thread}</boolProp>
          <stringProp name="variableNames">userId</stringProp>
        </CSVDataSet>
        <hashTree/>"""

    sync_xml = ""
    if sync_timer_users > 0:
        sync_xml = f"""
        <SyncTimer guiclass="TestBeanGUI" testclass="SyncTimer" testname="Synchronizing Timer" enabled="true">
          <stringProp name="groupSize">${{__P(threads,{sync_timer_users})}}</stringProp>
          <longProp name="timeoutInMs">10000</longProp>
        </SyncTimer>
        <hashTree/>"""

    assert_pattern = '&quot;code&quot;:&quot;0&quot;' if expect_code_zero else '&quot;code&quot;:'
    body_json = '{&quot;source&quot;:0,&quot;shopNumber&quot;:&quot;${__P(shopNumber,1810714735922956666)}&quot;,&quot;couponTemplateId&quot;:&quot;${__P(templateId,2000000000000000001)}&quot;}'

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">
  <hashTree>
    <TestPlan guiclass="TestPlanGui" testclass="TestPlan" testname="{test_name}" enabled="true">
      <boolProp name="TestPlan.functional_mode">false</boolProp>
      <boolProp name="TestPlan.tearDown_on_shutdown">true</boolProp>
      <boolProp name="TestPlan.serialize_threadgroups">false</boolProp>
      <elementProp name="TestPlan.user_defined_variables" elementType="Arguments"/>
    </TestPlan>
    <hashTree>
      <ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" testname="{test_name} ThreadGroup" enabled="true">
        <stringProp name="ThreadGroup.on_sample_error">continue</stringProp>
        <elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController" testname="Loop Controller" enabled="true">
          <boolProp name="LoopController.continue_forever">{continue_forever}</boolProp>
          <stringProp name="LoopController.loops">${{__P(loops,{loop_count})}}</stringProp>
        </elementProp>
        <stringProp name="ThreadGroup.num_threads">${{__P(threads,{default_threads})}}</stringProp>
        <stringProp name="ThreadGroup.ramp_time">${{__P(rampup,{default_rampup})}}</stringProp>
        <boolProp name="ThreadGroup.scheduler">{scheduler}</boolProp>
        <stringProp name="ThreadGroup.duration">${{__P(duration,{default_duration})}}</stringProp>
        <stringProp name="ThreadGroup.delay">0</stringProp>
        <boolProp name="ThreadGroup.same_user_on_next_iteration">true</boolProp>
      </ThreadGroup>
      <hashTree>{csv_xml}{sync_xml}
        <HeaderManager guiclass="HeaderPanel" testclass="HeaderManager" testname="HTTP Headers" enabled="true">
          <collectionProp name="HeaderManager.headers">
            <elementProp name="Content-Type" elementType="Header">
              <stringProp name="Header.name">Content-Type</stringProp>
              <stringProp name="Header.value">application/json</stringProp>
            </elementProp>
            <elementProp name="X-User-Id" elementType="Header">
              <stringProp name="Header.name">X-User-Id</stringProp>
              <stringProp name="Header.value">{user_header_val}</stringProp>
            </elementProp>
          </collectionProp>
        </HeaderManager>
        <hashTree/>
        <HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy" testname="{test_name}" enabled="true">
          <boolProp name="HTTPSampler.postBodyRaw">true</boolProp>
          <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
            <collectionProp name="Arguments.arguments">
              <elementProp name="" elementType="HTTPArgument">
                <boolProp name="HTTPArgument.always_encode">false</boolProp>
                <stringProp name="Argument.value">{body_json}</stringProp>
                <stringProp name="Argument.metadata">=</stringProp>
              </elementProp>
            </collectionProp>
          </elementProp>
          <stringProp name="HTTPSampler.domain">${{__P(host,127.0.0.1)}}</stringProp>
          <stringProp name="HTTPSampler.port">${{__P(port,10020)}}</stringProp>
          <stringProp name="HTTPSampler.protocol">http</stringProp>
          <stringProp name="HTTPSampler.path">{path}</stringProp>
          <stringProp name="HTTPSampler.method">POST</stringProp>
          <boolProp name="HTTPSampler.follow_redirects">true</boolProp>
          <boolProp name="HTTPSampler.auto_redirects">false</boolProp>
          <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
          <boolProp name="HTTPSampler.DO_MULTIPART_POST">false</boolProp>
          <stringProp name="HTTPSampler.connect_timeout">5000</stringProp>
          <stringProp name="HTTPSampler.response_timeout">15000</stringProp>
        </HTTPSamplerProxy>
        <hashTree>
          <ResponseAssertion guiclass="AssertionGui" testclass="ResponseAssertion" testname="JSON Code Assertion" enabled="true">
            <collectionProp name="Asserion.test_strings">
              <stringProp name="1">{assert_pattern}</stringProp>
            </collectionProp>
            <stringProp name="Assertion.test_field">Assertion.response_data</stringProp>
            <boolProp name="Assertion.assume_success">false</boolProp>
            <intProp name="Assertion.test_type">16</intProp>
          </ResponseAssertion>
          <hashTree/>
        </hashTree>
      </hashTree>
    </hashTree>
  </hashTree>
</jmeterTestPlan>
"""


if __name__ == "__main__":
    # Scenario A: Read Path
    write_file(
        "A1_query_db_direct.jmx",
        http_get_plan(
            "A1_Query_DB_Direct",
            "/api/engine/benchmark/template/db-direct",
            [("shopNumber", "${__P(shopNumber,1810714735922956666)}"), ("couponTemplateId", "${__P(templateId,2000000000000000001)}")],
            default_threads=100, default_rampup=3, default_duration=20, expect_code_zero=True,
        ),
    )
    write_file(
        "A2_query_multilevel_cache.jmx",
        http_get_plan(
            "A2_Query_Multilevel_Cache",
            "/api/engine/coupon-template/query",
            [("shopNumber", "${__P(shopNumber,1810714735922956666)}"), ("couponTemplateId", "${__P(templateId,2000000000000000001)}")],
            default_threads=100, default_rampup=3, default_duration=20, expect_code_zero=True,
        ),
    )
    write_file(
        "A3_cache_breakdown_stampede.jmx",
        http_get_plan(
            "A3_Cache_Breakdown_Stampede",
            "/api/engine/coupon-template/query",
            [("shopNumber", "${__P(shopNumber,1810714735922956666)}"), ("couponTemplateId", "${__P(templateId,2000000000000000001)}")],
            default_threads=100, default_rampup=1, default_duration=0, default_loops=1, sync_timer_users=100, expect_code_zero=True,
        ),
    )
    write_file(
        "A4_cache_penetration_bloom.jmx",
        http_get_plan(
            "A4_Cache_Penetration_Bloom",
            "/api/engine/coupon-template/query",
            [("shopNumber", "${__P(shopNumber,1810714735922956666)}"), ("couponTemplateId", "${invalidTemplateId}")],
            default_threads=50, default_rampup=1, default_duration=0, default_loops=20, csv_var="invalidTemplateId", expect_code_zero=False,
        ),
    )

    # Scenario B: Write Path (Seckill)
    write_file(
        "B1_redeem_db_baseline.jmx",
        http_post_redeem_plan(
            "B1_Redeem_DB_Baseline",
            "/api/engine/benchmark/redeem/db-baseline",
            default_threads=100, default_rampup=2, default_duration=20, use_csv_user=True, expect_code_zero=True, stop_on_eof=True,
        ),
    )
    write_file(
        "B2_redeem_sync_sustained.jmx",
        http_post_redeem_plan(
            "B2_Redeem_Sync_Sustained",
            "/api/engine/user-coupon/redeem",
            default_threads=100, default_rampup=2, default_duration=20, use_csv_user=True, expect_code_zero=True, stop_on_eof=True,
        ),
    )
    write_file(
        "B2_redeem_sync_contention.jmx",
        http_post_redeem_plan(
            "B2_Redeem_Sync_Contention",
            "/api/engine/user-coupon/redeem",
            default_threads=200, default_rampup=1, default_duration=0, default_loops=50, use_csv_user=True, expect_code_zero=False, stop_on_eof=True,
        ),
    )
    write_file(
        "B3_redeem_mq_sustained.jmx",
        http_post_redeem_plan(
            "B3_Redeem_MQ_Sustained",
            "/api/engine/user-coupon/redeem-mq",
            default_threads=100, default_rampup=2, default_duration=20, use_csv_user=True, expect_code_zero=True, stop_on_eof=True,
        ),
    )
    write_file(
        "B3_redeem_mq_contention.jmx",
        http_post_redeem_plan(
            "B3_Redeem_MQ_Contention",
            "/api/engine/user-coupon/redeem-mq",
            default_threads=200, default_rampup=1, default_duration=0, default_loops=50, use_csv_user=True, expect_code_zero=False, stop_on_eof=True,
        ),
    )
    write_file(
        "B4_single_user_idempotent.jmx",
        http_post_redeem_plan(
            "B4_Single_User_Idempotent",
            "/api/engine/user-coupon/redeem",
            default_threads=200, default_rampup=1, default_duration=0, default_loops=1, use_csv_user=False,
            fixed_user_id="1999999999999999999", sync_timer_users=200, expect_code_zero=False,
        ),
    )
