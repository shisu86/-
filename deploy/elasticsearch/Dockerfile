# 带 IK 中文分词的 Elasticsearch。
#
# 为什么需要：
# 官方镜像只有 standard 分词器，中文按单字切分，BM25 会把「验证」拆成
# 「验」「证」，任何一个字出现都算命中，召回噪声大；KG 分词器按词切，
# 关键词检索质量明显更好（索引 mapping 里的 ES_ANALYZER=ik_max_word）。
#
# 版本必须与 ES 完全一致：插件与主版本不匹配时 ES 会拒绝启动。
ARG ES_VERSION=8.15.0
FROM docker.elastic.co/elasticsearch/elasticsearch:${ES_VERSION}

ARG IK_VERSION=8.15.0
# 国内可访问的插件镜像源；离线环境改为把 zip 放到构建目录并 COPY 进来：
#   COPY analysis-ik-${IK_VERSION}.zip /tmp/ik.zip
#   RUN bin/elasticsearch-plugin install --batch file:///tmp/ik.zip
ARG IK_PLUGIN_URL=https://get.infini.cloud/elasticsearch/analysis-ik/${IK_VERSION}

RUN bin/elasticsearch-plugin install --batch "${IK_PLUGIN_URL}"
